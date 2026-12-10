# J.A.R.V.I.S. AI Voice & Multimodal Assistant

[English](#english) | [العربية](#العربية)

---

<a name="english"></a>
## 🇬🇧 English

**J.A.R.V.I.S.** is a real-time, hands-free AI desktop assistant built with Python, the **Google Gemini Live API**, **PyQt6**, **OpenWakeWord**, and **WebRTC Acoustic Echo Cancellation (AEC)**. It features an Iron Man–inspired animated holographic HUD, wake-word activation, live voice/text interaction, optional camera/screen vision, system tray integration, and extensible function-calling tools.

### ✨ Features
- **Hands-Free Wake Word Detection:** Uses `openwakeword` (`hey_jarvis_v0.1`) to wake up from standby mode and to end an active conversation when saying *"Hey Jarvis"*.
- **Real-Time Bidirectional Audio & Barge-In:** Streams microphone input and Gemini audio output simultaneously with WebRTC Echo Cancellation (`pywebrtc-audio` or `aec-audio-processing`) so you can interrupt Jarvis mid-sentence.
- **Sci-Fi PyQt6 HUD:**
  - Animated rotating rings and 36 radial frequency bars reactive to voice/audio levels.
  - Real-time status indicator (`STANDBY`, `LISTENING`, `SPEAKING`, `BUSY`).
  - Live color-coded **Log & Transcript** sidebar for user speech, Jarvis responses, and tool calls.
  - Built-in rounded prompt input box to type commands at any time (even in standby).
- **Multimodal Vision Modes:** Supports `--mode camera` (webcam), `--mode screen` (screen capture), or `--mode none` (audio/text only).
- **System Tray Support:** Closing the window minimizes Jarvis to the Windows system tray (`pystray`) while keeping wake-word detection active in the background.
- **Built-in Tools & Context:** Includes web search (Tavily), local time, website opening, and Islamic prayer times / Hijri date context (via Aladhan API).

---

### 📋 Prerequisites
- **OS:** Windows (uses `winsound` and `ctypes.windll.shell32` for audio cues and taskbar AppUserModelID).
- **Python:** Python 3.10+ (Python 3.11+ recommended; `exceptiongroup` and `taskgroup` are used as fallbacks for Python < 3.11).
- **API Keys:**
  - `GEMINI_API_KEY` (Google Gemini API)
  - `TAVILY_API_KEY` (Tavily Web Search API)

---

### 🛠️ Installation

1. **Clone the repository:**
   ```bash
   git clone https://github.com/abdo1radwan/J.A.R.V.I.S_public.git
   cd J.A.R.V.I.S_public
