import argparse
import asyncio
import io
import json
import math
import os
import queue
import sys
import threading
import time
import traceback
import winsound
import cv2
from google import genai
from google.genai import types
import mss
import numpy as np
from openwakeword.model import Model
from PIL import Image
import pyaudio
import requests
from tavily import TavilyClient
import pystray
import ctypes
import webbrowser
# --- PyQt6 GUI Imports ---
from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QObject
from PyQt6.QtGui import QPainter, QColor, QPen, QBrush, QPixmap, QFont
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLineEdit,
    QTextEdit,
    QLabel,
    QFrame,
)


#if anything goes wrong google ai studio would be your best friend
# ------------- custom external tools-----------------

# i didn't include all the tools because the have personal info and i don't have time to edit it all
def open_website(URL: str = None):
    """takes a url and opens it in the browser
    Args:
        URL (str): url of the website
    """
    webbrowser.open(URL)
    return "done"



# Compatibility for Python < 3.11
if sys.version_info < (3, 11, 0):
    import exceptiongroup
    import taskgroup

    asyncio.TaskGroup = taskgroup.TaskGroup
    asyncio.ExceptionGroup = exceptiongroup.ExceptionGroup


# =====================================================================
# API Clients & Tools
# =====================================================================

TAVILY_API_KEY = os.environ.get(
    "TAVILY_API_KEY"
)
GEMINI_API_KEY = os.environ.get(
    "GEMINI_API_KEY"
)

tavily_client = TavilyClient(api_key=TAVILY_API_KEY)
client = genai.Client(api_key=GEMINI_API_KEY)


def search_web(query: str) -> str:
    """Searches the web for up-to-date information, news, or current events."""
    try:
        response = tavily_client.search(
            query=query,
            max_results=3,
            search_depth="basic",
        )
        results = response.get("results", [])
        if not results:
            return "No results found."

        snippets = [f"- {r['title']}: {r['content']}" for r in results]
        return "\n\n".join(snippets)
    except Exception as e:
        return f"Search error: {e}"


def get_prayer_times() -> str:
    """Gets today's Islamic prayer times (Fajr, Sunrise, Dhuhr, Asr, Maghrib, Isha)
    and the current Hijri date for New Damietta, Egypt.
    """
    url = "https://api.aladhan.com/v1/timings"
    params = {
        "latitude": 31.4385,
        "longitude": 31.6669,
        "method": 5,  
    }
    try:
        response = requests.get(url, params=params, timeout=5)
        response.raise_for_status()
        data = response.json()["data"]
        raw_timings = data["timings"]

        prayers_data = {
            "city": "New Damietta",
            "gregorian_date": data["date"]["readable"],
            "hijri_date": f"{data['date']['hijri']['day']} {data['date']['hijri']['month']['en']} {data['date']['hijri']['year']}",
            "prayers": {
                "Fajr": raw_timings["Fajr"],
                "Sunrise": raw_timings["Sunrise"],
                "Dhuhr": raw_timings["Dhuhr"],
                "Asr": raw_timings["Asr"],
                "Maghrib": raw_timings["Maghrib"],
                "Isha": raw_timings["Isha"],
            },
        }
        return json.dumps(prayers_data)
    except Exception as e:
        return json.dumps({"error": f"Failed to retrieve prayer times: {e}"})


def get_local_time():
    local_time_str = time.strftime("%Y-%m-%d %I:%M:%S", time.localtime())
    return f"Time: {local_time_str}, Timezone name: {time.tzname[0]}"


# =====================================================================
# Thread-Safe GUI Communication Bridge & Queues
# =====================================================================

class AssistantBridge(QObject):
    """Signals to communicate safely from background assistant threads to the Qt GUI."""
    log_signal = pyqtSignal(str, str)         # category/speaker, message text
    status_signal = pyqtSignal(str)           # "STANDBY", "LISTENING", "SPEAKING", "BUSY"
    audio_level_signal = pyqtSignal(float)    
    show_window_signal = pyqtSignal()
    hide_window_signal = pyqtSignal()
    exit_app_signal = pyqtSignal()

bridge = AssistantBridge()
pending_text_prompts = queue.Queue()
active_session_instance = None  


def log_ui(category: str, message: str):
    """Logs to stdout and dispatches formatted text to the UI sidebar."""
    print(f"[{category}] {message}")
    bridge.log_signal.emit(category, message)


# =====================================================================
#                    Audio & WebRTC AEC Helpers
# =====================================================================

FORMAT = pyaudio.paInt16
CHANNELS = 1
AUDIO_RATE = 16000

CHUNK_10MS_SAMPLES = 160
CHUNK_10MS_BYTES = CHUNK_10MS_SAMPLES * 2

WAKE_ACCUMULATE_FRAMES = 8
CHUNK_STANDBY_SAMPLES = 1280

pya = pyaudio.PyAudio()


def calculate_rms(audio_bytes: bytes) -> float:
    """Calculates normalized RMS amplitude for visualization."""
    if not audio_bytes:
        return 0.0
    pcm = np.frombuffer(audio_bytes, dtype=np.int16)
    if len(pcm) == 0:
        return 0.0
    rms = np.sqrt(np.mean(pcm.astype(np.float32) ** 2))
    return float(np.clip(rms / 4000.0, 0.0, 1.0))


def resample_24k_to_16k(audio_bytes: bytes) -> bytes:
    """Downsamples Gemini 24kHz output to 16kHz for AEC reference and playback."""
    if not audio_bytes:
        return b""
    pcm16 = np.frombuffer(audio_bytes, dtype=np.int16)
    out_len = int(len(pcm16) * 16000 / 24000)
    indices = np.linspace(0, len(pcm16) - 1, out_len)
    return np.interp(indices, np.arange(len(pcm16)), pcm16).astype(np.int16).tobytes()


class EchoCanceller:
    """Unified wrapper supporting pywebrtc-audio or aec-audio-processing."""

    def __init__(self, sample_rate=16000, delay_ms=40):
        self.sample_rate = sample_rate
        try:
            from pywebrtc_audio import AudioProcessor

            self.backend = "pywebrtc_audio"
            self.ap = AudioProcessor(
                sample_rate=sample_rate,
                echo_cancellation=True,
                noise_suppression=True,
                auto_gain_control=True,
                stream_delay_ms=delay_ms,
            )
            print("[Audio] Initialized pywebrtc-audio (WebRTC AEC3 active).")
        except ImportError:
            try:
                from aec_audio_processing import AudioProcessor

                self.backend = "aec_audio_processing"
                self.ap = AudioProcessor(
                    enable_aec=True, enable_ns=True, enable_agc=True
                )
                self.ap.set_stream_format(sample_rate, 1)
                self.ap.set_reverse_stream_format(sample_rate, 1)
                self.ap.set_stream_delay(delay_ms)
                print("[Audio] Initialized aec-audio-processing (AEC active).")
            except ImportError:
                raise ImportError(
                    "\n[Error] No WebRTC AEC library found!\n"
                    "Please install pywebrtc-audio: pip install pywebrtc-audio numpy\n"
                )

    def process(self, near_bytes: bytes, far_bytes: bytes) -> bytes:
        if self.backend == "pywebrtc_audio":
            near_np = np.frombuffer(near_bytes, dtype=np.int16)
            far_np = np.frombuffer(far_bytes, dtype=np.int16)
            return self.ap.process(near_np, far_np).tobytes()
        else:
            self.ap.process_reverse_stream(far_bytes)
            return self.ap.process_stream(near_bytes)


# =====================================================================
#                   Gemini Live API Configuration
# =====================================================================



MODEL = "gemini-4-live"
DEFAULT_MODE = "none"
system_prompt = str(get_prayer_times()) +""""""

CONFIG = types.LiveConnectConfig(
    response_modalities=["AUDIO"],
    system_instruction=types.Content(
        parts=[
            types.Part.from_text(
                text=(
                    f"{system_prompt}\n"
                    "You are Jarvis, a fast, helpful, and natural voice assistant. "
                    "If I ask about prayer times, Athan, or the Islamic/Hijri calendar, "
                    "always speak in a deep Saturated british accent slowly like jarvis"
                )
            )
        ]
    ),
    speech_config=types.SpeechConfig(
        voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Enceladus")
        )
    ),
    input_audio_transcription=types.AudioTranscriptionConfig(),
    output_audio_transcription=types.AudioTranscriptionConfig(),
    context_window_compression=types.ContextWindowCompressionConfig(
        trigger_tokens=25600,
        sliding_window=types.SlidingWindow(target_tokens=12800),
    ),
    tools=[
        search_web,
        get_local_time,
        open_website
    ],
)


# =====================================================================
# AudioVideoLoop with UI Synchronization
# =====================================================================

class AudioVideoLoop:

    def __init__(self, video_mode=DEFAULT_MODE, wake_model=None, initial_text=None):
        self.video_mode = video_mode
        self.wake_model = wake_model
        self.initial_text = initial_text

        self.session = None
        self.out_queue = asyncio.Queue(maxsize=10)
        self.stop_event = asyncio.Event()

        self.speaker_queue = queue.Queue()
        self.mic_clean_queue = queue.Queue()
        self.audio_stop_event = threading.Event()
        self.aec = EchoCanceller(sample_rate=AUDIO_RATE, delay_ms=40)

    def _audio_duplex_worker(self):
        mic_info = pya.get_default_input_device_info()

        in_stream = pya.open(
            format=FORMAT,
            channels=CHANNELS,
            rate=AUDIO_RATE,
            input=True,
            input_device_index=mic_info["index"],
            frames_per_buffer=CHUNK_10MS_SAMPLES,
        )

        out_stream = pya.open(
            format=FORMAT,
            channels=CHANNELS,
            rate=AUDIO_RATE,
            output=True,
            frames_per_buffer=CHUNK_10MS_SAMPLES,
        )

        silence_10ms = b"\x00" * CHUNK_10MS_BYTES

        try:
            while not self.audio_stop_event.is_set():
                raw_mic = in_stream.read(CHUNK_10MS_SAMPLES, exception_on_overflow=False)

                try:
                    speaker_chunk = self.speaker_queue.get_nowait()
                    out_stream.write(speaker_chunk)
                    far_ref = speaker_chunk
                    level = calculate_rms(speaker_chunk)
                    bridge.audio_level_signal.emit(level)
                except queue.Empty:
                    far_ref = silence_10ms

                clean_mic = self.aec.process(raw_mic, far_ref)

                if far_ref == silence_10ms:
                    mic_level = calculate_rms(clean_mic)
                    bridge.audio_level_signal.emit(mic_level)

                self.mic_clean_queue.put(clean_mic)
        finally:
            in_stream.stop_stream()
            in_stream.close()
            out_stream.stop_stream()
            out_stream.close()

    async def pump_clean_audio_to_api(self):
        buffer = bytearray()
        session_start_time = asyncio.get_event_loop().time()
        cooldown_seconds = 2.5
        target_bytes = CHUNK_10MS_BYTES * WAKE_ACCUMULATE_FRAMES

        try:
            while not self.stop_event.is_set():
                while not self.mic_clean_queue.empty():
                    buffer.extend(self.mic_clean_queue.get_nowait())

                if len(buffer) >= target_bytes:
                    data = bytes(buffer[:target_bytes])
                    del buffer[:target_bytes]

                    if self.wake_model and (
                        asyncio.get_event_loop().time() - session_start_time > cooldown_seconds
                    ):
                        audio_frame = np.frombuffer(data, dtype=np.int16)
                        prediction = self.wake_model.predict(audio_frame)
                        if any(score > 0.5 for score in prediction.values()):
                            log_ui("System", "🛑 'Hey Jarvis' detected! Stopping session...")
                            self.stop_event.set()
                            break

                    payload = {
                        "data": data,
                        "mime_type": f"audio/pcm;rate={AUDIO_RATE}",
                    }
                    try:
                        self.out_queue.put_nowait(payload)
                    except asyncio.QueueFull:
                        _ = self.out_queue.get_nowait()
                        self.out_queue.put_nowait(payload)

                await asyncio.sleep(0.01)
        except asyncio.CancelledError:
            pass

    async def pump_typed_prompts(self):
        """Monitors UI prompt input and sends text directly to the model."""
        if self.initial_text:
            log_ui("You (Prompt)", self.initial_text)
            await self.session.send(input=self.initial_text, end_of_turn=True)

        while not self.stop_event.is_set():
            try:
                prompt_text = await asyncio.to_thread(pending_text_prompts.get, timeout=0.1)
                log_ui("You (Prompt)", prompt_text)
                bridge.status_signal.emit("BUSY")
                await self.session.send(input=prompt_text, end_of_turn=True)
            except queue.Empty:
                await asyncio.sleep(0.05)
            except Exception:
                pass

    async def receive_audio(self):
        try:
            while not self.stop_event.is_set():
                async for response in self.session.receive():
                    if self.stop_event.is_set():
                        return

                    # 1. Tool Call Execution
                    if response.tool_call:
                        bridge.status_signal.emit("BUSY")
                        function_responses = []
                        for call in response.tool_call.function_calls:
                            log_ui("Tool Call", f"{call.name}({call.args})")

                            if call.name == "search_web":
                                query = call.args.get("query", "")
                                result = await asyncio.to_thread(search_web, query)
                            elif call.name == "get_local_time":
                                result = await asyncio.to_thread(get_local_time)
                            elif call.name == "open_website":
                                URL = call.args.get("URL", "")
                                result = await asyncio.to_thread(open_website, URL)
                            else:
                                result = f"Tool {call.name} not recognized."

                            log_ui("Tool Result", str(result)[:200])

                            function_responses.append(
                                types.FunctionResponse(
                                    name=call.name,
                                    id=call.id,
                                    response={"result": result},
                                )
                            )

                        if function_responses:
                            await self.session.send_tool_response(function_responses=function_responses)
                        continue

                    # 2. Server Content & Barge-In
                    server_content = response.server_content
                    if server_content is None:
                        continue

                    if server_content.interrupted:
                        with self.speaker_queue.mutex:
                            self.speaker_queue.queue.clear()
                        bridge.status_signal.emit("LISTENING")

                    if server_content.model_turn:
                        bridge.status_signal.emit("SPEAKING")
                        for part in server_content.model_turn.parts:
                            if part.inline_data:
                                audio_16k = resample_24k_to_16k(part.inline_data.data)
                                for i in range(0, len(audio_16k), CHUNK_10MS_BYTES):
                                    frame = audio_16k[i : i + CHUNK_10MS_BYTES]
                                    if len(frame) == CHUNK_10MS_BYTES:
                                        self.speaker_queue.put(frame)

                    if server_content.input_transcription:
                        log_ui("You", server_content.input_transcription.text)
                        bridge.status_signal.emit("LISTENING")

                    if server_content.output_transcription:
                        log_ui("Jarvis", server_content.output_transcription.text)
                        bridge.status_signal.emit("SPEAKING")

        except asyncio.CancelledError:
            pass

    async def send_realtime(self):
        try:
            while not self.stop_event.is_set():
                msg = await self.out_queue.get()
                blob = types.Blob(data=msg["data"], mime_type=msg["mime_type"])
                if msg["mime_type"].startswith("audio/"):
                    await self.session.send_realtime_input(audio=blob)
                else:
                    await self.session.send_realtime_input(video=blob)
        except asyncio.CancelledError:
            pass

    def _capture_frame(self, cap):
        ret, frame = cap.read()
        if not ret:
            return None
        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(frame_rgb)
        img.thumbnail([1024, 1024])
        image_io = io.BytesIO()
        img.save(image_io, format="jpeg")
        return {"mime_type": "image/jpeg", "data": image_io.getvalue()}

    async def capture_frames(self):
        cap = await asyncio.to_thread(cv2.VideoCapture, 0)
        try:
            while not self.stop_event.is_set():
                frame = await asyncio.to_thread(self._capture_frame, cap)
                if frame is None:
                    break
                await asyncio.sleep(1.0)
                await self.out_queue.put(frame)
        except asyncio.CancelledError:
            pass
        finally:
            cap.release()

    def _capture_screen(self):
        sct = mss.mss()
        monitor = sct.monitors[0]
        i = sct.grab(monitor)
        img = Image.frombytes("RGB", i.size, i.rgb)
        image_io = io.BytesIO()
        img.save(image_io, format="jpeg")
        return {"mime_type": "image/jpeg", "data": image_io.getvalue()}

    async def capture_screen(self):
        try:
            while not self.stop_event.is_set():
                frame = await asyncio.to_thread(self._capture_screen)
                if frame is None:
                    break
                await asyncio.sleep(1.0)
                await self.out_queue.put(frame)
        except asyncio.CancelledError:
            pass

    async def run(self):
        global active_session_instance
        self.audio_stop_event.clear()
        audio_thread = threading.Thread(target=self._audio_duplex_worker, daemon=True)
        audio_thread.start()

        try:
            async with (
                client.aio.live.connect(model=MODEL, config=CONFIG) as session,
                asyncio.TaskGroup() as tg,
            ):
                self.session = session
                active_session_instance = self
                self.out_queue = asyncio.Queue(maxsize=10)
                self.stop_event.clear()

                tg.create_task(self.pump_clean_audio_to_api())
                tg.create_task(self.pump_typed_prompts())
                tg.create_task(self.send_realtime())
                tg.create_task(self.receive_audio())

                if self.video_mode == "camera":
                    tg.create_task(self.capture_frames())
                elif self.video_mode == "screen":
                    tg.create_task(self.capture_screen())

                await self.stop_event.wait()
                raise asyncio.CancelledError("Session ended")
        except asyncio.CancelledError:
            pass
        except ExceptionGroup as EG:
            traceback.print_exception(EG)
        finally:
            active_session_instance = None
            self.audio_stop_event.set()
            audio_thread.join(timeout=1.0)


# =====================================================================
# Animated Sci-Fi Visualizer Widget (Center-Left)
# =====================================================================

class JarvisVisualizerWidget(QWidget):
    """Draws animated holographic rotating rings and sound waves with Jarvis logo."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.angle = 0.0
        self.audio_level = 0.0
        self.smoothed_level = 0.0
        self.status = "STANDBY"

        self.logo_pixmap = None
        if os.path.exists("Jarvis.png"):
            self.logo_pixmap = QPixmap("Jarvis.png")

        # 30 FPS render timer
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._on_tick)
        self.timer.start(33)

        bridge.audio_level_signal.connect(self.set_audio_level)
        bridge.status_signal.connect(self.set_status)

    def set_audio_level(self, level: float):
        self.audio_level = level

    def set_status(self, status: str):
        self.status = status
        self.update()

    def _on_tick(self):
        # Smooth interpolation of sound wave amplitude
        self.smoothed_level += (self.audio_level - self.smoothed_level) * 0.25
        self.audio_level *= 0.9  # Decay

        # Rotate speed depends on activity
        speed = 2.0 if self.status in ["SPEAKING", "LISTENING"] else 0.8
        self.angle = (self.angle + speed) % 360
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        width = self.width()
        height = self.height()
        cx = width / 2.0
        cy = height / 2.0
        base_radius = min(width, height) * 0.32

        # 1. Background dark radial gradient
        gradient = QtGui.QRadialGradient(cx, cy, base_radius * 1.6)
        gradient.setColorAt(0.0, QColor(8, 20, 36, 240))
        gradient.setColorAt(0.7, QColor(4, 9, 18, 255))
        gradient.setColorAt(1.0, QColor(2, 4, 8, 255))
        painter.fillRect(self.rect(), gradient)

        # Color palette (Iron Man Jarvis Cyan)
        cyan = QColor(0, 229, 255)
        blue = QColor(0, 119, 255)
        glow_cyan = QColor(0, 229, 255, 60)

        # 2. Outer Segmented Ring (Rotating Clockwise)
        painter.save()
        painter.translate(cx, cy)
        painter.rotate(self.angle)
        outer_pen = QPen(cyan, 2.5)
        painter.setPen(outer_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        r_outer = base_radius + 30
        for i in range(0, 360, 45):
            painter.drawArc(
                int(-r_outer), int(-r_outer), int(r_outer * 2), int(r_outer * 2),
                i * 16, 25 * 16
            )
        painter.restore()

        # 3. Dynamic Audio Frequency Waves (36 Radial Bars)
        num_bars = 36
        painter.save()
        painter.translate(cx, cy)
        for i in range(num_bars):
            deg = i * (360 / num_bars)
            rad = math.radians(deg)
            # Modulate bar length with sound level & trigonometric ripples
            pulsing = math.sin(rad * 4 + math.radians(self.angle * 2))
            bar_len = 10 + self.smoothed_level * 55 * (0.6 + 0.4 * pulsing)

            r_start = base_radius + 5
            r_end = r_start + bar_len

            x1 = r_start * math.cos(rad)
            y1 = r_start * math.sin(rad)
            x2 = r_end * math.cos(rad)
            y2 = r_end * math.sin(rad)

            painter.setPen(QPen(cyan if self.smoothed_level > 0.15 else blue, 2.0))
            painter.drawLine(QtCore.QPointF(x1, y1), QtCore.QPointF(x2, y2))
        painter.restore()

        # 4. Inner Tick Ring (Rotating Counter-Clockwise)
        painter.save()
        painter.translate(cx, cy)
        painter.rotate(-self.angle * 0.7)
        painter.setPen(QPen(QColor(0, 229, 255, 120), 1.5))
        for deg in range(0, 360, 10):
            rad = math.radians(deg)
            x1 = (base_radius - 12) * math.cos(rad)
            y1 = (base_radius - 12) * math.sin(rad)
            x2 = (base_radius - 4) * math.cos(rad)
            y2 = (base_radius - 4) * math.sin(rad)
            painter.drawLine(QtCore.QPointF(x1, y1), QtCore.QPointF(x2, y2))
        painter.restore()

        # 5. Glowing Pulsing Aura Ring
        pulse_radius = base_radius - 18 + (self.smoothed_level * 18)
        painter.setPen(QPen(cyan, 2.0))
        painter.setBrush(QBrush(glow_cyan))
        painter.drawEllipse(
            QtCore.QPointF(cx, cy), pulse_radius, pulse_radius
        )

        # 6. Central Logo (Jarvis.png or Holographic Core)
        logo_size = int(base_radius * 1.1)
        if self.logo_pixmap and not self.logo_pixmap.isNull():
            scaled = self.logo_pixmap.scaled(
                logo_size,
                logo_size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            # Clip into smooth circle
            clip_path = QtGui.QPainterPath()
            clip_path.addEllipse(
                QtCore.QPointF(cx, cy), logo_size / 2.0, logo_size / 2.0
            )
            painter.save()
            painter.setClipPath(clip_path)
            painter.drawPixmap(
                int(cx - scaled.width() / 2),
                int(cy - scaled.height() / 2),
                scaled,
            )
            painter.restore()
        else:
            # Fallback Arc Reactor Core
            painter.setPen(QPen(cyan, 3))
            painter.setBrush(QBrush(QColor(0, 229, 255, 40)))
            painter.drawEllipse(QtCore.QPointF(cx, cy), 35, 35)
            font = QFont("Segoe UI", 12, QFont.Weight.Bold)
            painter.setFont(font)
            painter.setPen(QColor(255, 255, 255))
            painter.drawText(
                QtCore.QRectF(cx - 50, cy - 15, 100, 30),
                Qt.AlignmentFlag.AlignCenter,
                "JARVIS",
            )

        # 7. Status HUD Text beneath the core
        status_colors = {
            "STANDBY": QColor(100, 150, 180),
            "LISTENING": QColor(0, 229, 255),
            "SPEAKING": QColor(0, 255, 150),
            "BUSY": QColor(255, 180, 0),
        }
        painter.setFont(QFont("Consolas", 11, QFont.Weight.Bold))
        painter.setPen(status_colors.get(self.status, cyan))
        painter.drawText(
            QtCore.QRectF(0, height - 35, width, 30),
            Qt.AlignmentFlag.AlignCenter,
            f"● {self.status}",
        )


# =====================================================================
# Main Application Window Layout
# =====================================================================

class JarvisMainWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("J.A.R.V.I.S.")
        self.resize(950, 600)
        self.setMinimumSize(850, 500)

        self._apply_dark_theme()
        self._init_ui()

        # Connect bridge signals
        bridge.log_signal.connect(self.append_log)
        bridge.show_window_signal.connect(self.show_and_activate)
        bridge.hide_window_signal.connect(self.hide)
        bridge.exit_app_signal.connect(self.close_and_exit)

    def _apply_dark_theme(self):
        self.setStyleSheet("""
            QMainWindow {
                background-color: #070b14;
            }
            QWidget {
                color: #e0e6ed;
                font-family: 'Segoe UI', Consolas, sans-serif;
            }
            QTextEdit {
                background-color: #0c1220;
                border: 1px solid #1a2a44;
                border-radius: 12px;
                padding: 12px;
                color: #d1d5db;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 12px;
            }
            QLineEdit {
                background-color: #0c1424;
                border: 2px solid #005577;
                border-radius: 22px;
                padding: 10px 20px;
                color: #00e5ff;
                font-size: 14px;
            }
            QLineEdit:focus {
                border: 2px solid #00e5ff;
                background-color: #101c32;
            }
            QLabel {
                color: #00e5ff;
                font-size: 13px;
                font-weight: bold;
                letter-spacing: 1px;
            }
        """)

    def _init_ui(self):
        central_widget = QWidget(self)
        self.setCentralWidget(central_widget)

        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(16)

        # --- LEFT PANEL: Animation (Top) + Prompt Box (Bottom) ---
        left_layout = QVBoxLayout()
        left_layout.setSpacing(12)

        self.visualizer = JarvisVisualizerWidget(self)
        left_layout.addWidget(self.visualizer, stretch=9)

        # Rounded Prompt Input Box
        self.prompt_box = QLineEdit(self)
        self.prompt_box.setPlaceholderText("Ask Jarvis anything or type a command... (Press Enter)")
        self.prompt_box.returnPressed.connect(self._handle_prompt_submit)
        left_layout.addWidget(self.prompt_box, stretch=1)

        main_layout.addLayout(left_layout, stretch=7)

        # --- RIGHT PANEL: Vertical Log & Text Output Panel ---
        right_layout = QVBoxLayout()
        right_layout.setSpacing(8)

        log_title = QLabel("LOG & TRANSCRIPT", self)
        right_layout.addWidget(log_title)

        self.log_panel = QTextEdit(self)
        self.log_panel.setReadOnly(True)
        right_layout.addWidget(self.log_panel)

        main_layout.addLayout(right_layout, stretch=3)

    def _handle_prompt_submit(self):
        text = self.prompt_box.text().strip()
        if not text:
            return
        self.prompt_box.clear()
        pending_text_prompts.put(text)

    def append_log(self, category: str, message: str):
        """Color-coded HTML logging to the sidebar."""
        colors = {
            "You": "#38ef7d",
            "You (Prompt)": "#00ffc8",
            "Jarvis": "#00e5ff",
            "Tool Call": "#ffb84d",
            "Tool Result": "#e2a93b",
            "System": "#7a889b",
        }
        color = colors.get(category, "#a0aec0")
        timestamp = time.strftime("%H:%M:%S")

        html = f"""
            <div style='margin-bottom: 6px;'>
                <span style='color: #4a5568;'>[{timestamp}]</span>
                <b style='color: {color};'> {category}:</b>
                <span style='color: #cbd5e0;'> {message}</span>
            </div>
        """
        self.log_panel.append(html)
        self.log_panel.moveCursor(QtGui.QTextCursor.MoveOperation.End)

    def show_and_activate(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event):
        """Intercepts window close: Hides to tray, keeping Jarvis alive."""
        event.ignore()
        self.hide()
        log_ui("System", "Window minimized to system tray. Jarvis is still listening.")

    def close_and_exit(self):
        """Called when user explicitly chooses 'Exit' from tray."""
        self.hide()
        QApplication.quit()


# =====================================================================
# Main Standby Wake Word Loop (Runs in Background Thread)
# =====================================================================

def main_program(args):
    wakeword_name = "hey_jarvis_v0.1"
    wake_model = Model(wakeword_models=[wakeword_name], inference_framework="onnx")

    standby_mic = pya.open(
        format=FORMAT,
        channels=CHANNELS,
        rate=AUDIO_RATE,
        input=True,
        frames_per_buffer=CHUNK_STANDBY_SAMPLES,
    )

    log_ui("System", f"Standby active. Listening for '{wakeword_name}'...")
    bridge.status_signal.emit("STANDBY")

    try:
        while True:
            # Check if user typed a prompt while Jarvis was in standby
            manual_text = None
            try:
                manual_text = pending_text_prompts.get_nowait()
            except queue.Empty:
                pass

            raw_audio = standby_mic.read(CHUNK_STANDBY_SAMPLES, exception_on_overflow=False)
            frame_np = np.frombuffer(raw_audio, dtype=np.int16)

            # Subtle pulse visualizer for mic levels in standby
            rms = calculate_rms(raw_audio)
            bridge.audio_level_signal.emit(rms * 0.4)

            predictions = wake_model.predict(frame_np)
            wake_detected = any(score > 0.5 for score in predictions.values())

            if wake_detected or (manual_text is not None):
                if wake_detected:
                    log_ui("System", "✨ Wake word detected!")
                bridge.status_signal.emit("LISTENING")

                if os.path.exists("e.wav"):
                    winsound.PlaySound("e.wav", winsound.SND_ASYNC)

                standby_mic.stop_stream()
                wake_model.reset()

                log_ui("System", "🎙️ Jarvis is listening... (Say 'Hey Jarvis' to stop)")
                conversation_loop = AudioVideoLoop(
                    video_mode=args.mode,
                    wake_model=wake_model,
                    initial_text=manual_text,
                )
                asyncio.run(conversation_loop.run())

                # Reset and resume standby
                if os.path.exists("e2.wav"):
                    winsound.PlaySound("e2.wav", winsound.SND_ASYNC)

                log_ui("System", "💤 Live session ended. Resuming standby mode...")
                bridge.status_signal.emit("STANDBY")
                time.sleep(0.5)
                wake_model.reset()
                standby_mic.start_stream()

    except KeyboardInterrupt:
        log_ui("System", "Stopping Jarvis...")
    finally:
        standby_mic.stop_stream()
        standby_mic.close()


# =====================================================================
# Pystray Tray Setup (Background Worker)
# =====================================================================

def run_pystray_tray():
    """Runs the system tray icon in a dedicated background thread."""
    if os.path.exists("Jarvis.png"):
        image = Image.open("Jarvis.png")
    else:
        # Fallback 64x64 blue icon if Jarvis.png is not present
        image = Image.new("RGB", (64, 64), color=(0, 229, 255))

    def on_open(icon, item):
        bridge.show_window_signal.emit()

    def on_hide(icon, item):
        bridge.hide_window_signal.emit()

    def on_exit(icon, item):
        bridge.exit_app_signal.emit()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Open Jarvis", on_open, default=True),
        pystray.MenuItem("Hide Jarvis", on_hide),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Exit", on_exit),
    )

    icon = pystray.Icon("Jarvis", image, "Jarvis AI Assistant", menu=menu)
    icon.run()


# =====================================================================
# Application Entry Point
# =====================================================================

if __name__ == "__main__":
    # --- 1. Tell Windows this process has its own Taskbar Identity ---
    try:
        myappid = "myironman.jarvis.ai.assistant.v1"  # Arbitrary unique ID string
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
    except Exception as e:
        print(f"Could not set AppUserModelID: {e}")

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mode",
        type=str,
        default=DEFAULT_MODE,
        choices=["camera", "screen", "none"],
        help="Video capture mode",
    )
    args, _ = parser.parse_known_args()

    # --- 2. Initialize Qt Application & Apply Icon ---
    app = QApplication(sys.argv)
    
    # Load Jarvis icon
    if os.path.exists("Jarvis.png"):
        app_icon = QtGui.QIcon("Jarvis.png")
        app.setWindowIcon(app_icon)  # Sets taskbar & window icon across app

    window = JarvisMainWindow()
    if os.path.exists("Jarvis.png"):
        window.setWindowIcon(QtGui.QIcon("Jarvis.png"))
        
    window.show()

    # --- 3. Start Pystray Icon in Background Thread ---
    tray_thread = threading.Thread(target=run_pystray_tray, daemon=True)
    tray_thread.start()

    # --- 4. Start Assistant Engine in Background Thread ---
    assistant_thread = threading.Thread(target=main_program, args=(args,), daemon=True)
    assistant_thread.start()

    # --- 5. Run Qt Main Event Loop ---
    sys.exit(app.exec())
