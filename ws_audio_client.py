import sounddevice as sd
import numpy as np
import os
import json
import asyncio
import websockets
import pyperclip
import pyautogui
import time
import threading
import sys
import traceback
from PyQt5.QtWidgets import QApplication, QMainWindow, QSystemTrayIcon, QMenu, QAction
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtCore import Qt, pyqtSlot, QObject, pyqtSignal, QTimer
from PyQt5.QtGui import QIcon, QPixmap, QColor, QPainter
from PyQt5.QtWebChannel import QWebChannel
import os

def resource_path(relative_path):
    """ 获取资源的绝对路径，兼容 PyInstaller 打包后的路径 """
    if hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)

CONFIG = {
    "ws_url": os.getenv("WS_ASR_URL", "your_ws_url"),  # 替换为实际的 WebSocket 地址
    "token": os.getenv("ASR_TOKEN", "your_token")
}

# 全局变量
recording = False
selected_device = None  # 默认自动选择设备
window = None

recording_lock = threading.Lock()
current_transcription = ""

# 用于音频队列和事件循环
audio_queue = None
ws_loop = None
stop_event = None

HTML_CONTENT = """
<!DOCTYPE html>
<html lang="zh">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <style>
        :root {
            --bg-color: rgba(30, 30, 30, 0.9);
            --text-color: #e0e0e0;
            --btn-bg-start: #4CAF50;
            --btn-hover-start: #45a049;
            --btn-bg-stop: #f44336;
            --btn-hover-stop: #da190b;
            --border-radius: 16px;
        }

        body, html {
            margin: 0;
            padding: 0;
            width: 100%;
            height: 100%;
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background-color: transparent !important;
            overflow: hidden;
        }

        .wrapper {
            width: 100%;
            height: 100%;
            padding: 10px;
            box-sizing: border-box;
            background-color: transparent;
        }

        .container {
            display: flex;
            flex-direction: column;
            width: 100%;
            height: 100%;
            box-sizing: border-box;
            background-color: var(--bg-color);
            border-radius: var(--border-radius);
            box-shadow: 0 6px 20px rgba(0, 0, 0, 0.4);
            border: 1px solid rgba(255, 255, 255, 0.1);
            backdrop-filter: blur(12px);
            overflow: hidden;
        }

        /* 顶部拖拽区域 */
        .pywebview-drag-region {
            height: 50px; /* 增加高度以容纳更大的按钮 */
            width: 100%;
            -webkit-app-region: drag;
            flex-shrink: 0;
            cursor: move;
        }

        .content {
            flex: 1;
            padding: 0 15px 15px 15px;
            display: flex;
            flex-direction: column;
            overflow: hidden;
        }

        .text-display {
            flex: 8;
            background-color: rgba(0, 0, 0, 0.3);
            border-radius: 10px;
            padding: 15px 20px;
            font-size: 28px; /* 字号大幅调大 */
            color: var(--text-color);
            line-height: 1.5;
            overflow-y: auto;
            word-wrap: break-word;
            border: 1px solid rgba(255, 255, 255, 0.05);
            scrollbar-width: thin;
            scrollbar-color: #555 transparent;
        }

        .text-display::-webkit-scrollbar { width: 4px; }
        .text-display::-webkit-scrollbar-track { background: transparent; }
        .text-display::-webkit-scrollbar-thumb { background-color: #555; border-radius: 2px; }

        .controls {
            flex: 2;
            display: flex;
            justify-content: center;
            align-items: center;
            flex-shrink: 0;
            margin-top: 10px;
        }

        button {
            border: none;
            border-radius: 35px;
            padding: 16px 50px; /* 按钮变大 */
            font-size: 24px;     /* 字体变大 */
            font-weight: 600;
            color: white;
            cursor: pointer;
            transition: all 0.2s ease;
            box-shadow: 0 4px 12px rgba(0, 0, 0, 0.4);
            outline: none;
            -webkit-app-region: no-drag;
            white-space: nowrap;
        }

        button.start { background-color: var(--btn-bg-start); }
        button.start:hover { background-color: var(--btn-hover-start); transform: scale(1.05); }

        button.stop { background-color: var(--btn-bg-stop); animation: pulse 2s infinite; }
        button.stop:hover { background-color: var(--btn-hover-stop); transform: scale(1.05); }

        @keyframes pulse {
            0% { box-shadow: 0 0 0 0 rgba(244, 67, 54, 0.6); }
            70% { box-shadow: 0 0 0 12px rgba(244, 67, 54, 0); }
            100% { box-shadow: 0 0 0 0 rgba(244, 67, 54, 0); }
        }

        /* 速率显示 */
        .rate-display {
            position: absolute;
            top: 14px;
            left: 20px;
            font-size: 16px;
            color: #4CAF50;
            font-weight: 500;
            opacity: 0.9;
            -webkit-app-region: no-drag;
            pointer-events: none; /* 防止遮挡拖拽 */
        }

        /* 窗口控制按钮 */
        .window-controls {
            position: absolute;
            top: 11px; /* 微调位置使其居中 */
            right: 15px;
            display: flex;
            gap: 12px;
            z-index: 1000;
            -webkit-app-region: no-drag;
        }

        .win-btn {
            width: 28px;
            height: 28px;
            border-radius: 50%;
            display: flex;
            justify-content: center;
            align-items: center;
            cursor: pointer;
            font-size: 20px;
            color: white;
            opacity: 0.6;
            transition: opacity 0.2s, background-color 0.2s;
            font-family: Arial, sans-serif;
            border: none;
            padding: 0;
            background: rgba(255, 255, 255, 0.1);
            line-height: 1;
        }

        .win-btn:hover {
            opacity: 1;
            background: rgba(255, 255, 255, 0.2);
        }

        .win-btn.close:hover {
            background-color: #f44336;
        }

        .placeholder {
            color: #888;
            font-style: italic;
            text-align: center;
            margin-top: 10px;
            font-size: 22px;
        }
    </style>
</head>
<body>
    <div class="wrapper">
        <div class="container" id="main-container">
            <!-- 窗口速率显示 -->
            <div id="rate-display" class="rate-display"></div>
            
            <!-- 窗口控制 -->
            <div class="window-controls">
                <button class="win-btn" onclick="minimizeWindow()" title="最小化">−</button>
                <button class="win-btn close" onclick="closeApp()" title="关闭">×</button>
            </div>
            
            <!-- 隐藏式拖拽条 -->
            <div class="pywebview-drag-region" onmousedown="handleDrag(event)"></div>
            
            <div class="content">
                <div id="text-display" class="text-display">
                    <div class="placeholder">实时结果将显示在这里...</div>
                </div>
                
                <div class="controls">
                    <button id="toggle-btn" class="start" onclick="toggleRecording()">开始录音</button>
                </div>
            </div>
        </div>
    </div>

    <!-- Include QWebChannel for communication with Python -->
    <script src="qrc:///qtwebchannel/qwebchannel.js"></script>
    <script>
        let isRecording = false;
        const textDisplay = document.getElementById('text-display');
        const toggleBtn = document.getElementById('toggle-btn');
        
        var backend;
        new QWebChannel(qt.webChannelTransport, function (channel) {
            backend = channel.objects.backend;
        });

        function handleDrag(e) {
            if (backend && backend.start_drag) {
                backend.start_drag();
            }
        }

        function minimizeWindow() {
            if (backend && backend.minimize_window) {
                backend.minimize_window();
            }
        }

        function closeApp() {
            if (backend && backend.close_window) {
                backend.close_window();
            }
        }

        function toggleRecording() {
            if (!backend) {
                console.error("Qt backend not ready");
                return;
            }
            
            toggleBtn.disabled = true;
            toggleBtn.style.opacity = 0.7;
            
            backend.toggle_recording((response) => {
                updateUIState(response);
                toggleBtn.disabled = false;
                toggleBtn.style.opacity = 1;
            });
        }

        function updateUIState(recordingState) {
            isRecording = recordingState;
            if (isRecording) {
                toggleBtn.textContent = '结束录音';
                toggleBtn.className = 'stop';
                textDisplay.innerHTML = '<div class="placeholder" style="color: #4CAF50;">[录音中，请说话]</div>';
            } else {
                toggleBtn.textContent = '开始录音';
                toggleBtn.className = 'start';
            }
        }

        function pywebviewUpdateText(newText) {
            if (newText) {
                const textNode = document.createTextNode(newText);
                textDisplay.innerHTML = '';
                textDisplay.appendChild(textNode);
                textDisplay.scrollTop = textDisplay.scrollHeight;
            }
        }
        
        function pywebviewSetPlaceholder(placeholderHtml) {
            textDisplay.innerHTML = placeholderHtml;
            // 重置速率显示
            document.getElementById('rate-display').textContent = '';
        }

        function pywebviewUpdateRate(rateVal) {
            const rateEl = document.getElementById('rate-display');
            if (rateVal) {
                rateEl.textContent = `速率: ${rateVal} 字/秒`;
            } else {
                rateEl.textContent = '';
            }
        }
    </script>
</body>
</html>
"""

class Backend(QObject):
    # 定义信号用于跨线程更新 UI
    update_text_signal = pyqtSignal(str)
    set_placeholder_signal = pyqtSignal(str)
    update_rate_signal = pyqtSignal(str)

    def __init__(self, parent=None, window=None):
        super().__init__(parent)
        self.window = window
        # 连接信号到更新函数
        self.update_text_signal.connect(self._do_update_text)
        self.set_placeholder_signal.connect(self._do_set_placeholder)
        self.update_rate_signal.connect(self._do_update_rate)

    def _do_update_text(self, text):
        if self.window:
            safe_text = text.replace('\\', '\\\\').replace('`', '\\`').replace('$', '\\$')
            self.window.view.page().runJavaScript(f"pywebviewUpdateText(`{safe_text}`)")

    def _do_set_placeholder(self, html):
        if self.window:
            self.window.view.page().runJavaScript(f"pywebviewSetPlaceholder(`{html}`)")

    def _do_update_rate(self, rate_val):
        if self.window:
            self.window.view.page().runJavaScript(f"pywebviewUpdateRate(`{rate_val}`)")

    @pyqtSlot()
    def start_drag(self):
        try:
            if self.window:
                self.window.windowHandle().startSystemMove()
        except Exception:
            print(f"[DEBUG] Drag error: {traceback.format_exc()}")

    @pyqtSlot()
    def minimize_window(self):
        if self.window:
            print("[系统] 窗口隐藏至托盘...")
            self.window.hide()

    @pyqtSlot()
    def close_window(self):
        print("[系统] 正在关闭程序...")
        QApplication.quit()

    @pyqtSlot(result=bool)
    def toggle_recording(self):
        global recording
        try:
            with recording_lock:
                if not recording:
                    recording = True
                    print("[系统] 用户点击开始录音...")
                    threading.Thread(target=start_websocket_recording, daemon=True).start()
                    return True
                else:
                    recording = False
                    print("[系统] 用户点击停止录音...")
                    update_float_window_status("停止录音中，请稍候...")
                    return False
        except Exception:
            print(f"[ERROR] toggle_recording 异常: {traceback.format_exc()}")
            return False

def list_audio_devices():
    print("\n=== 可用的音频输入设备 ===")
    devices = sd.query_devices()
    input_devices = []
    for i, device in enumerate(devices):
        if device.get('max_input_channels', 0) > 0:
            input_devices.append((i, device.get('name')))
            print(f"设备 {i}: {device.get('name')}")
    return input_devices

def update_float_window_status(text):
    global window
    if window and hasattr(window, 'backend'):
        # 使用信号机制确保在主线程执行 JS
        window.backend.update_text_signal.emit(text)

def update_float_window_rate(rate_val):
    global window
    if window and hasattr(window, 'backend'):
        window.backend.update_rate_signal.emit(rate_val)

async def ws_communication_loop():
    global audio_queue, stop_event, current_transcription
    
    current_transcription = ""
    uri = CONFIG["ws_url"]
    token = CONFIG["token"]
    
    try:
        # 恢复 ping_interval 但延长 ping_timeout，允许服务端有更充足的时间去处理（防止因为推理慢而断开）
        async with websockets.connect(
            uri, 
            max_size=None,
            ping_interval=20,
            ping_timeout=60
        ) as websocket:
            # 1. 发送鉴权
            await websocket.send(json.dumps({
                "token": token,
                "step_ms": 20,
                "chunk_size_sec": 1.0
            }))
            
            resp_str = await websocket.recv()
            resp = json.loads(resp_str)
            if resp.get("status") != "ready":
                print(f"服务器未准备好: {resp}")
                return
            
            # 2. 启动音频采集 (16kHz float32 单声道)
            def audio_callback(indata, frames, time_info, status):
                try:
                    if status:
                        print(f"[DEBUG] Audio status: {status}")
                    if recording:
                        if audio_queue is not None and ws_loop is not None:
                            ws_loop.call_soon_threadsafe(audio_queue.put_nowait, indata.copy())
                except Exception as e:
                    # 严禁在 callback 里抛出未捕获异常，否则可能导致 crash
                    pass
            
            stream = sd.InputStream(
                device=selected_device,
                channels=1,
                samplerate=16000,
                dtype='float32',
                callback=audio_callback
            )
            
            with stream:
                # 3. 循环发送和接收
                async def send_audio():
                    try:
                        buffer = bytearray()
                        while recording or not audio_queue.empty():
                            try:
                                chunk = await asyncio.wait_for(audio_queue.get(), timeout=0.1)
                                buffer.extend(chunk.tobytes())
                                
                                # 将切片攒到约 300 毫秒（16kHz float32 单声道 = 19200 bytes）再发送
                                # 极大减轻网络和服务器 I/O 频繁调用的压力
                                if len(buffer) >= 19200:
                                    await websocket.send(bytes(buffer))
                                    buffer.clear()
                            except asyncio.TimeoutError:
                                pass
                        
                        # 录音结束，发送剩余数据和 finish 标记
                        if buffer:
                            await websocket.send(bytes(buffer))
                        await websocket.send("finish")
                    except Exception as e:
                        print(f"发送音频任务异常: {e}")
                        traceback.print_exc()
                        stop_event.set()

                async def receive_text():
                    global current_transcription
                    start_time = time.time()
                    while True:
                        try:
                            msg_str = await websocket.recv()
                            msg = json.loads(msg_str)
                            text = msg.get("text", "")
                            
                            if text:
                                current_transcription = text
                                update_float_window_status(text)
                                
                                # 计算速率
                                duration = time.time() - start_time
                                if duration > 0.5: # 运行半秒以上再计算，防止除零或速率显示跳动剧烈
                                    rate = len(text) / duration
                                    update_float_window_rate(f"{rate:.1f}")
                            
                            if msg.get("is_final"):
                                current_transcription = text
                                stop_event.set()
                                break
                        except websockets.exceptions.ConnectionClosed:
                            print("WebSocket 连接已关闭")
                            stop_event.set()
                            break
                        except Exception as e:
                            print(f"接收消息异常: {e}")
                            stop_event.set()
                            break

                send_task = asyncio.create_task(send_audio())
                recv_task = asyncio.create_task(receive_text())
                
                await stop_event.wait()
                print("[DEBUG] Stop event triggered.")
                
                # 等待任务结束
                send_task.cancel()
                recv_task.cancel()

                # 清理
                record_finished_flow()

    except Exception as e:
        print(f"[ERROR] WebSocket/Communication loop error: {traceback.format_exc()}")
        record_finished_flow(success=False)

def start_websocket_recording():
    global audio_queue, ws_loop, stop_event
    ws_loop = asyncio.new_event_loop()
    asyncio.set_event_loop(ws_loop)
    
    audio_queue = asyncio.Queue()
    stop_event = asyncio.Event()
    
    try:
        ws_loop.run_until_complete(ws_communication_loop())
    finally:
        ws_loop.close()
        ws_loop = None
def record_finished_flow(success=True):
    global current_transcription, window
    try:
        if success and current_transcription:
            pyperclip.copy(current_transcription)
            print(f"[系统] 转写完成，内容已复制: {current_transcription[:30]}...")
            if window and hasattr(window, 'backend'):
                window.backend.set_placeholder_signal.emit(
                    '<div class=\"placeholder\" style=\"color: #4CAF50;\">转写已完成，已复制并粘贴!<br>提示：可以点击输入处获取光标</div>'
                )
            
            time.sleep(0.1)
            # 因为webview获取了焦点，触发键盘Ctrl+V可能仅仅作用在当前程序不可见的地方。
            # 这里如果使用快捷方式，我们还是保留，但是可能会被某些应用屏蔽焦点。
            pyautogui.hotkey('ctrl', 'v')
    except Exception as e:
        print(f"处理结果错误: {e}")

def select_audio_device():
    global selected_device
    input_devices = list_audio_devices()
    if not input_devices:
        return None
    print("\n请选择要使用的音频设备:")
    try:
        mode = int(input("1.通过编号 2.通过名称 (输入1或2): "))
        if mode == 1:
            choice = int(input("请输入设备编号: "))
            if 0 <= choice < len(input_devices):
                selected_device = choice
                print(f"已选择: {input_devices[choice][1]}")
                return choice
        elif mode == 2:
            device_name = input("请输入设备名称: ")
            matched = [(i, name) for i, name in input_devices if device_name.lower() in name.lower()]
            if len(matched) == 1:
                selected_device = matched[0][0]
                print(f"已选择: {matched[0][1]}")
                return selected_device
    except Exception:
        pass
    return None

class FloatingWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        # 设置窗口属性：无边框、置顶、任务栏隐藏、透明背景
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        
        self.resize(380, 480)
        
        # 创建 WebEngineView
        self.view = QWebEngineView(self)
        self.view.page().setBackgroundColor(Qt.transparent)
        
        # 设置 QWebChannel
        self.channel = QWebChannel()
        self.backend = Backend(self, window=self)
        self.channel.registerObject("backend", self.backend)
        self.view.page().setWebChannel(self.channel)
        
        self.view.setHtml(HTML_CONTENT)
        self.setCentralWidget(self.view)
        
        # 初始化系统托盘
        self.init_tray()

    def init_tray(self):
        # 尝试加载 SVG 图标，如果失败则使用生成的兜底图标
        icon_path = resource_path("icon.svg")
        if os.path.exists(icon_path):
            app_icon = QIcon(icon_path)
        else:
            # 兜底：创建一个简单的图标 (绿色圆圈)
            pixmap = QPixmap(64, 64)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setBrush(QColor("#4CAF50"))
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(4, 4, 56, 56)
            painter.end()
            app_icon = QIcon(pixmap)
        
        self.setWindowIcon(app_icon)
        self.tray_icon = QSystemTrayIcon(self)
        self.tray_icon.setIcon(app_icon)
        self.tray_icon.setToolTip("语音转文字助手")
        
        # 托盘菜单
        tray_menu = QMenu()
        show_action = QAction("显示窗口", self)
        show_action.triggered.connect(self.show_window)
        exit_action = QAction("退出程序", self)
        exit_action.triggered.connect(QApplication.quit)
        
        tray_menu.addAction(show_action)
        tray_menu.addSeparator()
        tray_menu.addAction(exit_action)
        
        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.activated.connect(self.on_tray_activated)
        self.tray_icon.show()

    def on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show_window()

    def show_window(self):
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized | Qt.WindowActive)
        self.activateWindow()
        self.raise_()

def get_default_device():
    """获取默认的输入设备"""
    try:
        # 尝试获取系统默认输入设备
        default_input = sd.default.device[0]
        if default_input is not None:
            return default_input
            
        # 如果获取不到默认的，退而求其次找第一个有输入的设备
        devices = sd.query_devices()
        for i, device in enumerate(devices):
            if device.get('max_input_channels', 0) > 0:
                return i
    except Exception as e:
        print(f"自动检测设备异常: {e}")
    return None

def main():
    global window, selected_device
    print("=== 语音转文字工具 (WebSocket流式) ===")
    
    if selected_device is None:
        selected_device = get_default_device()
        
    if selected_device is not None:
        try:
            device_info = sd.query_devices(selected_device)
            dev_name = device_info.get('name', '未知设备')
            print(f"默认使用输入设备 [{selected_device}]: {dev_name}")
        except Exception:
            print(f"默认使用设备 [{selected_device}]")
    else:
        print("未检测到音频输入设备，可能无法正常录音")
        
    ''' 去掉注释通过下面这行代码来配置输入设备
    # select_audio_device()
    '''
    
    app = QApplication(sys.argv)
    
    window = FloatingWindow()
    window.show()
    
    print("\n悬浮窗小组件启动中...")
    sys.exit(app.exec_())

if __name__ == "__main__":
    main()
