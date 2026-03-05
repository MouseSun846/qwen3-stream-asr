# coding=utf-8
import asyncio
import io
import json
import urllib.request
from typing import AsyncGenerator, Optional

import numpy as np
import soundfile as sf
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from pydub import AudioSegment

from qwen_asr import Qwen3ASRModel


ASR_MODEL_PATH = "/models"
API_TOKEN = "you-api-token"

security = HTTPBearer()

app = FastAPI(title="Qwen3 ASR API", description="Speech Recognition API using Qwen3-ASR")

asr_model: Optional[Qwen3ASRModel] = None

# Global lock to serialize vLLM model access across multiple websocket sessions
asr_lock = asyncio.Lock()


def verify_token(credentials: HTTPAuthorizationCredentials = Depends(security)) -> str:
    if credentials.credentials != API_TOKEN:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return credentials.credentials


class TranscribeRequest(BaseModel):
    audio_url: str


class StreamingTranscribeRequest(BaseModel):
    audio_url: str


class TranscribeResponse(BaseModel):
    text: str


class StreamingChunk(BaseModel):
    step_ms: int
    call_id: int
    text: str
    language: str
    is_final: bool = False


def _download_audio_bytes(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _convert_to_wav_bytes(audio_bytes: bytes, filename: str = "audio") -> bytes:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "wav"
    if ext == "wav":
        return audio_bytes
    audio = AudioSegment.from_file(io.BytesIO(audio_bytes), format=ext)
    wav_buffer = io.BytesIO()
    audio.export(wav_buffer, format="wav")
    return wav_buffer.getvalue()


def _read_wav_from_bytes(audio_bytes: bytes) -> tuple[np.ndarray, int]:
    with io.BytesIO(audio_bytes) as f:
        wav, sr = sf.read(f, dtype="float32", always_2d=False)
    if wav.ndim > 1:
        wav = wav.mean(axis=1)
    return np.asarray(wav, dtype=np.float32), int(sr)


def _resample_to_16k(wav: np.ndarray, sr: int) -> np.ndarray:
    if sr == 16000:
        return wav.astype(np.float32, copy=False)
    wav = wav.astype(np.float32, copy=False)
    dur = wav.shape[0] / float(sr)
    n16 = int(round(dur * 16000))
    if n16 <= 0:
        return np.zeros((0,), dtype=np.float32)
    x_old = np.linspace(0.0, dur, num=wav.shape[0], endpoint=False)
    x_new = np.linspace(0.0, dur, num=n16, endpoint=False)
    return np.interp(x_new, x_old, wav).astype(np.float32)


def _process_audio_bytes(audio_bytes: bytes, filename: str = "audio.wav") -> np.ndarray:
    wav_bytes = _convert_to_wav_bytes(audio_bytes, filename)
    wav, sr = _read_wav_from_bytes(wav_bytes)
    return _resample_to_16k(wav, sr)

def run_streaming_case(asr: Qwen3ASRModel, wav16k: np.ndarray, step_ms: int) -> str:
    sr = 16000
    step = int(round(step_ms / 1000.0 * sr))

    print(f"\n===== streaming step = {step_ms} ms =====")
    state = asr.init_streaming_state(
        unfixed_chunk_num=2,
        unfixed_token_num=5,
        chunk_size_sec=2.0,
    )

    pos = 0
    call_id = 0
    while pos < wav16k.shape[0]:
        seg = wav16k[pos : pos + step]
        pos += seg.shape[0]
        call_id += 1
        asr.streaming_transcribe(seg, state)
        print(f"[call {call_id:03d}] language={state.language!r} text={state.text!r}")

    asr.finish_streaming_transcribe(state)
    print(f"[final] language={state.language!r} text={state.text!r}")
    return state.text

@app.on_event("startup")
async def load_model():
    global asr_model
    asr_model = Qwen3ASRModel.LLM(
        model=ASR_MODEL_PATH,
        gpu_memory_utilization=0.8,
        max_new_tokens=256,
    )


@app.post("/transcribe", response_model=TranscribeResponse)
async def transcribe(
    audio_url: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    token: str = Depends(verify_token),
):
    if asr_model is None:
        raise HTTPException(status_code=503, detail="Model not loaded")
    if audio_url is None and file is None:
        raise HTTPException(status_code=400, detail="Either audio_url or file is required")
    try:
        if audio_url:
            audio_bytes = _download_audio_bytes(audio_url)
            filename = audio_url
        elif file:
            audio_bytes = await file.read()
            filename = file.filename or "audio.wav"
        else:
            raise HTTPException(status_code=400, detail="No audio input provided")
        wav16k = _process_audio_bytes(audio_bytes, filename)
        result = ''
        for step_ms in [500]:
            result = run_streaming_case(asr_model, wav16k, step_ms)
        return TranscribeResponse(text=result)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.websocket("/ws/transcribe")
async def websocket_transcribe(websocket: WebSocket):
    await websocket.accept()
    if asr_model is None:
        await websocket.close(code=1013, reason="Model not loaded")
        return

    try:
        config_msg = await websocket.receive_text()
        config = json.loads(config_msg)
        token = config.get("token")
        if token != API_TOKEN:
            await websocket.close(code=1008, reason="Invalid token")
            return
        
        step_ms = config.get("step_ms", 500)
        unfixed_chunk_num = config.get("unfixed_chunk_num", 2)
        unfixed_token_num = config.get("unfixed_token_num", 5)
        chunk_size_sec = config.get("chunk_size_sec", 2.0)
        
        await websocket.send_json({"status": "ready"})
    except Exception as e:
        await websocket.close(code=1003, reason=f"Config error: {e}")
        return

    state = asr_model.init_streaming_state(
        unfixed_chunk_num=unfixed_chunk_num,
        unfixed_token_num=unfixed_token_num,
        chunk_size_sec=chunk_size_sec,
    )

    loop = asyncio.get_running_loop()
    finished = False
    
    # 使用独立队列分离接收和处理逻辑，防止 run_in_executor 阻塞 websockets 原生的 ping/pong 处理
    audio_queue = asyncio.Queue()

    async def receiver():
        try:
            while True:
                message = await websocket.receive()
                await audio_queue.put(message)
                if "text" in message and message["text"] == "finish":
                    break
        except WebSocketDisconnect:
            pass
        except Exception as e:
            print(f"WebSocket 接收循环异常: {e}")
        finally:
            await audio_queue.put(None)  # 发送结束信号

    receive_task = asyncio.create_task(receiver())

    try:
        while True:
            message = await audio_queue.get()
            if message is None:
                break
            
            if "bytes" in message:
                audio_bytes = message["bytes"]
                if len(audio_bytes) % 4 != 0:
                    continue
                wav16k = np.frombuffer(audio_bytes, dtype=np.float32).reshape(-1)
                
                async with asr_lock:
                    await loop.run_in_executor(None, asr_model.streaming_transcribe, wav16k, state)
                
                await websocket.send_json({
                    "language": getattr(state, "language", ""),
                    "text": getattr(state, "text", ""),
                    "is_final": False
                })
                
            elif "text" in message:
                text_msg = message["text"]
                if text_msg == "finish":
                    finished = True
                    async with asr_lock:
                        await loop.run_in_executor(None, asr_model.finish_streaming_transcribe, state)
                    await websocket.send_json({
                        "language": getattr(state, "language", ""),
                        "text": getattr(state, "text", ""),
                        "is_final": True
                    })
                    break
    except Exception as e:
        print(f"WebSocket 处理循环异常: {e}")
    finally:
        receive_task.cancel()
        if not finished:
            try:
                # Ensure the model's streaming state is properly flushed even if the connection dropped unexpectedly
                async with asr_lock:
                    await loop.run_in_executor(None, asr_model.finish_streaming_transcribe, state)
            except Exception as e:
                print(f"Failed to cleanup streaming state: {e}")
        try:
            await websocket.close()
        except Exception:
            pass


@app.get("/health")
async def health():
    return {"status": "ok", "model_loaded": asr_model is not None}




if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)