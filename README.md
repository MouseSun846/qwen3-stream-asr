# Qwen3-ASR 实时语音转文字

基于 Qwen3-ASR-1.7B 模型的实时语音流式识别系统，包含 WebSocket API 服务端和 PyQt5 图形界面的客户端。

## 功能特点

- 🎯 **实时流式识别**：低延迟的实时语音转文字
- 🖥️ **友好的图形界面**：透明悬浮窗口，支持拖拽和系统托盘
- 📋 **自动复制粘贴**：识别完成后自动复制到剪贴板并粘贴
- 🔊 **音频设备配置**：支持多种音频输入设备选择
- 🔐 **API 鉴权保护**：安全的 API 访问控制
- 🌐 **WebSocket 通信**：高效的实时数据传输

## 项目结构

```
qwen-stream-asr/
├── api.py              # FastAPI WebSocket 服务端
├── ws_audio_client.py   # PyQt5 客户端应用
└── README.md           # 项目说明文档
```

## 模型信息

- **模型名称**: Qwen3-ASR-1.7B
- **模型类型**: 语音识别 (ASR)
- **支持语言**: 中文为主，支持多语言识别
- **流式处理**: 支持实时流式语音识别

## 服务端部署

### 1. Docker 部署（推荐）

```bash
docker run --restart always \
    --gpus '"device=6"' \
    -e HF_ENDPOINT=https://hf-mirror.com \
    --name qwen3-asr \
    --net way \
    -v /data/Qwen/Qwen3-ASR-1.7B:/models \
    --shm-size=4gb \
    -v /path/to/api.py:/data/shared/Qwen3-ASR/api.py \
    -itd \
    --entrypoint bash \
    vllm:nightly-audio \
    -c "cd /data/shared/Qwen3-ASR && python api.py"
```

**参数说明**:
- `--gpus '"device=6"'`: 指定使用的 GPU 设备
- `HF_ENDPOINT`: HuggingFace 镜像端点（可选，用于加速模型下载）
- `/models`: 挂载 Qwen3-ASR-1.7B 模型路径
- `--shm-size`: 设置共享内存大小（建议 4GB 或更大）

### 2. 本地部署

```bash
# 安装依赖
pip install fastapi uvicorn websockets soundfile numpy pydub pillow

# 设置环境变量
export ASR_MODEL_PATH="/path/to/Qwen3-ASR-1.7B"
export API_TOKEN="your-api-token"

# 启动服务
python api.py
```

服务将在 `http://0.0.0.0:8000` 启动

## 客户端使用

### 环境要求

```bash
pip install PyQt5 PyQtWebEngine sounddevice numpy websockets pyperclip pyautogui
```

### 配置连接

编辑 `ws_audio_client.py` 中的配置：

```python
CONFIG = {
    "ws_url": "ws://your-server:8000/ws/transcribe",  # WebSocket 服务地址
    "token": "your-api-token"                         # API 访问令牌
}
```

### 运行客户端

```bash
python ws_audio_client.py
```

## API 接口说明

### WebSocket 端点: `/ws/transcribe`

**连接步骤**:
1. 建立连接后，发送配置信息：
   ```json
   {
       "token": "your-api-token",
       "step_ms": 20,               // 音频切片时长（毫秒）
       "unfixed_chunk_num": 2,      // 非固定块数量
       "unfixed_token_num": 5,      // 非固定令牌数量
       "chunk_size_sec": 1.0        // 块大小（秒）
   }
   ```
2. 服务器返回 `{"status": "ready"}` 表示准备就绪
3. 发送音频数据（16kHz float32 单声道）
4. 接收识别结果：
   ```json
   {
       "language": "zh",
       "text": "识别的文本内容",
       "is_final": false    // false:中间结果, true:最终结果
   }
   ```

### REST API 端点: `/transcribe`

支持音频文件或 URL 的语音转文字

```bash
curl -X POST \
  http://localhost:8000/transcribe \
  -H "Authorization: Bearer your-api-token" \
  -F "file=@audio.wav"
```

## 客户端界面说明

- **悬浮窗口**: 透明背景的图形界面，可拖拽移动
- **实时显示**: 动态显示识别的文本内容
- **速率显示**: 显示实时识别速率（字/秒）
- **一键操作**: 点击按钮开始/停止录音
- **系统托盘**: 最小化到托盘，支持快捷操作

## 使用流程

1. 启动服务端 API
2. 运行客户端应用
3. 点击"开始录音"按钮
4. 对着麦克风说话
5. 系统实时显示识别结果
6. 点击"结束录音"或自动停止
7. 识别结果自动复制并粘贴到光标位置

## 故障排除

### 常见问题

1. **无法连接 WebSocket**
   - 检查服务器地址和端口
   - 确认 API Token 正确
   - 检查防火墙设置

2. **音频设备问题**
   - 运行 `python ws_audio_client.py` 查看可用设备列表
   - 取消注释 `select_audio_device()` 手动选择设备

3. **识别延迟高**
   - 调整 `step_ms` 参数（推荐 20-50ms）
   - 确保 GPU 资源充足
   - 检查网络连接质量

4. **Docker 部署失败**
   - 确认 GPU 驱动安装正确
   - 检查模型文件路径
   - 调整共享内存大小

## 开发说明

### 自定义配置

可以通过环境变量配置：

```bash
export WS_ASR_URL="ws://localhost:8000/ws/transcribe"
export ASR_TOKEN="your-token"
```

### 构建可执行文件

使用 PyInstaller 打包客户端：

```bash
pip install pyinstaller
pyinstaller --onefile --windowed --name "语音助手" ws_audio_client.py
```

## 许可证

本项目基于 MIT 许可证开源。

## 贡献

欢迎提交 Issue 和 Pull Request！

## 更新日志

- v1.0.0: 初始版本，支持实时流式语音识别
- 支持 WebSocket 通信
- 支持 PyQt5 图形界面
- 支持自动复制粘贴功能