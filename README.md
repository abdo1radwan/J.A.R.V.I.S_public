# J.A.R.V.I.S. AI Voice & Multimodal Assistant

[English](#english) | [العربية](#العربية)

Repository: [https://github.com/abdo1radwan/J.A.R.V.I.S_public](https://github.com/abdo1radwan/J.A.R.V.I.S_public.git)

---

<a name="english"></a>
## 🇬🇧 English

**J.A.R.V.I.S.** is a real-time, hands-free AI desktop assistant built with Python, the **Google Gemini Live API**, **PyQt6**, **OpenWakeWord**, and **WebRTC Acoustic Echo Cancellation (AEC)**. It features an animated holographic HUD, wake-word activation, live voice/text interaction, optional camera/screen vision, system tray integration, and extensible function-calling tools.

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
   ```

2. **Create and activate a virtual environment (recommended):**
   ```bash
   python -m venv venv
   venv\Scripts\activate
   ```

3. **Install required dependencies:**
   ```bash
   pip install google-genai PyQt6 pyaudio numpy openwakeword pillow opencv-python mss requests tavily-python pystray pywebrtc-audio
   ```
   > **Note:** If `pywebrtc-audio` fails to install, you can install `aec-audio-processing` instead (`public.py` automatically falls back to it).
   > If using Python `< 3.11`, also install: `pip install exceptiongroup taskgroup`.

4. **Set Environment Variables:**
   In PowerShell:
   ```powershell
   $env:GEMINI_API_KEY="your_gemini_api_key"
   $env:TAVILY_API_KEY="your_tavily_api_key"
   ```
   Or in Command Prompt (`cmd`):
   ```cmd
   set GEMINI_API_KEY=your_gemini_api_key
   set TAVILY_API_KEY=your_tavily_api_key
   ```

5. **Optional Asset Files (Place in the same directory as `public.py`):**
   - `Jarvis.png` — Used for the central holographic core, window icon, and system tray icon (falls back to a drawn core/icon if omitted).
   - `e.wav` — Sound effect played when the wake word triggers a session.
   - `e2.wav` — Sound effect played when a live session ends.

---

### 🚀 Usage

Run the assistant with your preferred video mode:

```bash
# Audio & Text only (default)
python public.py

# Audio + Webcam vision
python public.py --mode camera

# Audio + Screen sharing vision
python public.py --mode screen
```

- **Start a session:** Say **"Hey Jarvis"** or type a prompt into the bottom text box and press `Enter`.
- **Stop a session:** Say **"Hey Jarvis"** again (after the 2.5-second cooldown).
- **Minimize / Exit:** Clicking the window `X` button hides Jarvis to the system tray. Right-click the tray icon and select **Exit** to completely close the app.

---

### 🧩 Built-in Tools

| Tool Name | Description |
| :--- | :--- |
| `search_web(query)` | Searches the web using Tavily and returns the top 3 snippets. |
| `get_local_time()` | Returns the current local date, time, and timezone name. |
| `open_website(URL)` | Opens the specified URL in the default web browser. |
| `get_prayer_times()` | Fetches today's prayer times and Hijri date for `system_prompt` on startup. |

---

### 🛠️ How to Add New Function Tools

Because `public.py` handles Gemini Live API tool calls manually in an asynchronous loop, adding a new tool requires **3 steps**:

#### Step 1: Define your Python function
Add your function under `# ------------- custom external tools-----------------` in `public.py`. Include **type hints** and a clear **docstring** so Gemini knows when and how to call the tool:

```python
def get_weather(city: str) -> str:
    """Gets the current weather for a given city.
    Args:
        city (str): The name of the city to check the weather for.
    """
    # Replace with your actual logic or API call
    return f"The weather in {city} is currently sunny and 24°C."
```

#### Step 2: Register the tool in `CONFIG`
Find `CONFIG = types.LiveConnectConfig(...)` in `public.py` and add your function to the `tools` list:

```python
    tools=[
        search_web,
        get_local_time,
        open_website,
        get_weather,  # <-- Add your new function here
    ],
```

#### Step 3: Handle execution inside `AudioVideoLoop.receive_audio()`
Find `# 1. Tool Call Execution` inside `receive_audio()` in `public.py` and add an `elif` branch for your tool name using `await asyncio.to_thread(...)`:

```python
if call.name == "search_web":
    query = call.args.get("query", "")
    result = await asyncio.to_thread(search_web, query)
elif call.name == "get_local_time":
    result = await asyncio.to_thread(get_local_time)
elif call.name == "open_website":
    URL = call.args.get("URL", "")
    result = await asyncio.to_thread(open_website, URL)
elif call.name == "get_weather":  # <-- Handle your new tool here
    city = call.args.get("city", "")
    result = await asyncio.to_thread(get_weather, city)
else:
    result = f"Tool {call.name} not recognized."
```

> **Tip:** Make sure the argument names in `call.args.get("...")` match the exact parameter names defined in Step 1.

---

### ⚙️ Customization Notes
- **Model & Voice:** Change `MODEL` (`"gemini-4-live"`) or `voice_name` (`"Enceladus"`) inside `CONFIG` to match your desired Gemini Live model and voice.
- **Prayer Times Location:** Update `latitude`, `longitude`, and `city` in `get_prayer_times()` to match your location.

---
---

<a name="العربية"></a>
## 🇸🇦 العربية

**J.A.R.V.I.S.** هو مساعد شخصي ذكي يعمل بالصوت والنص في الوقت الفعلي، مبني باستخدام لغة بايثون وواجهة **Google Gemini Live API** ومكتبة **PyQt6** و **OpenWakeWord** مع تقنية **WebRTC لإلغاء الصدى (AEC)**. يتميز بواجهة رسومية متحركة، وتفعيل عبر كلمة التنبيه، ودعم للمقاطعة أثناء الحديث، ورؤية عبر الكاميرا أو الشاشة، وتكامل مع شريط المهام (System Tray)، وإمكانية إضافة أدوات (Function Tools) مخصصة بسهولة.

### ✨ المميزات
- **التفعيل التلقائي بكلمة التنبيه (Wake Word):** يستخدم `openwakeword` (`hey_jarvis_v0.1`) للاستماع في الخلفية وتشغيل المحادثة عند قول *"Hey Jarvis"*، وكذلك لإنهاء المحادثة عند قولها مرة أخرى.
- **صوت ثنائي الاتجاه مع دعم المقاطعة (Barge-In):** يرسل صوت الميكروفون ويستقبل صوت الرد في نفس الوقت مع نظام إلغاء الصدى WebRTC (`pywebrtc-audio` أو `aec-audio-processing`)، مما يتيح لك مقاطعة المساعد أثناء حديثه.
- **واجهة رسومية مستقبلية (PyQt6 HUD):**
  - حلقات دوارة متحركة وموجات صوتية تفاعلية تتغير مع مستوى الصوت.
  - مؤشر حالة فوري (`STANDBY`, `LISTENING`, `SPEAKING`, `BUSY`).
  - لوحة جانبية للسجل والنصوص (**Log & Transcript**) لعرض الكلام والأوامر والنتائج بألوان مميزة.
  - مربع إدخال نصي لكتابة الأوامر في أي وقت (حتى أثناء وضع الاستعداد).
- **أوضاع الرؤية المتعددة:** يدعم مشاركة الكاميرا (`--mode camera`) أو الشاشة (`--mode screen`) أو الصوت والنص فقط (`--mode none`).
- **العمل في الخلفية (System Tray):** عند إغلاق النافذة، يختفي البرنامج إلى أيقونة شريط النظام (`pystray`) مع استمراره في الاستماع.
- **أدوات مدمجة:** بحث الويب عبر Tavily، معرفة الوقت المحلي، فتح المواقع في المتصفح، ومواقيت الصلاة والتاريخ الهجري (عبر Aladhan API).

---

### 📋 المتطلبات الأساسية
- **نظام التشغيل:** Windows (يستخدم `winsound` و `ctypes.windll.shell32` للمؤثرات الصوتية وأيقونة شريط المهام).
- **بايثون:** Python 3.10 أو أحدث (يُفضل 3.11+؛ تتوفر بدائل تلقائية للإصدارات الأقدم عبر `exceptiongroup` و `taskgroup`).
- **مفاتيح الـ API:**
  - `GEMINI_API_KEY` (من Google AI Studio / Gemini API)
  - `TAVILY_API_KEY` (من Tavily للبحث في الويب)

---

### 🛠️ التثبيت والإعداد

1. **استنساخ المستودع (Clone):**
   ```bash
   git clone https://github.com/abdo1radwan/J.A.R.V.I.S_public.git
   cd J.A.R.V.I.S_public
   ```

2. **إنشاء وتفعيل بيئة افتراضية (موصى به):**
   ```bash
   python -m venv venv
   venv\Scripts\activate
   ```

3. **تثبيت المكتبات المطلوبة:**
   ```bash
   pip install google-genai PyQt6 pyaudio numpy openwakeword pillow opencv-python mss requests tavily-python pystray pywebrtc-audio
   ```
   > **ملاحظة:** إذا واجهت مشكلة في تثبيت `pywebrtc-audio`، يمكنك تثبيت `aec-audio-processing` بدلاً منها وسيتعرف عليها الكود تلقائياً.
   > إذا كنت تستخدم Python أقل من 3.11، قم بتثبيت: `pip install exceptiongroup taskgroup`.

4. **إعداد متغيرات البيئة (Environment Variables):**
   في PowerShell:
   ```powershell
   $env:GEMINI_API_KEY="your_gemini_api_key"
   $env:TAVILY_API_KEY="your_tavily_api_key"
   ```
   أو في موجه الأوامر (`cmd`):
   ```cmd
   set GEMINI_API_KEY=your_gemini_api_key
   set TAVILY_API_KEY=your_tavily_api_key
   ```

5. **ملفات اختيارية (توضع في نفس مجلد `public.py`):**
   - `Jarvis.png` — يُستخدم كشعار في منتصف الواجهة وأيقونة للنافذة وشريط النظام (يظهر تصميم افتراضي في حال عدم وجوده).
   - `e.wav` — صوت تنبيه عند بدء الاستماع.
   - `e2.wav` — صوت تنبيه عند انتهاء الجلسة.

---

### 🚀 طريقة التشغيل

شغّل البرنامج مع تحديد وضع الرؤية المطلوب:

```bash
# وضع الصوت والنص فقط (الافتراضي)
python public.py

# وضع الصوت + الكاميرا
python public.py --mode camera

# وضع الصوت + مشاركة الشاشة
python public.py --mode screen
```

- **بدء المحادثة:** قل **"Hey Jarvis"** أو اكتب أمرك في مربع النص واضغط `Enter`.
- **إنهاء المحادثة:** قل **"Hey Jarvis"** مرة أخرى (بعد مرور 2.5 ثانية من بدء الجلسة).
- **الإخفاء / الخروج:** زر الإغلاق `X` يخفي النافذة إلى شريط النظام. لإغلاق البرنامج بالكامل، اضغط بزر الفأرة الأيمن على أيقونة البرنامج في شريط النظام واختر **Exit**.

---

### 🧩 الأدوات المدمجة (Built-in Tools)

| اسم الأداة | الوصف |
| :--- | :--- |
| `search_web(query)` | البحث في الويب عبر Tavily وإرجاع أهم 3 نتائج. |
| `get_local_time()` | إرجاع التاريخ والوقت المحلي واسم المنطقة الزمنية. |
| `open_website(URL)` | فتح الرابط المحدد في متصفح الويب الافتراضي. |
| `get_prayer_times()` | جلب مواقيت الصلاة والتاريخ الهجري وإضافتها إلى `system_prompt` عند التشغيل. |

---

### 🛠️ طريقة إضافة أدوات برمجية جديدة (Function Tools)

نظراً لأن `public.py` يعالج استدعاءات الأدوات (Tool Calls) يدوياً في حلقة غير متزامنة، فإن إضافة أي أداة جديدة تتطلب **3 خطوات**:

#### الخطوة 1: تعريف الدالة في بايثون
أضف دالتك الجديدة تحت قسم `# ------------- custom external tools-----------------` في ملف `public.py`. احرص على كتابة **أنواع البيانات (Type Hints)** و **وصف واضح (Docstring)** لأن نموذج Gemini يعتمد عليهما لفهم وظيفة الأداة ومعاملاتها:

```python
def get_weather(city: str) -> str:
    """Gets the current weather for a given city.
    Args:
        city (str): The name of the city to check the weather for.
    """
    # ضع هنا كود الأداة الفعلي أو استدعاء الـ API
    return f"The weather in {city} is currently sunny and 24°C."
```

#### الخطوة 2: تسجيل الأداة داخل `CONFIG`
ابحث عن `CONFIG = types.LiveConnectConfig(...)` في ملف `public.py` وأضف اسم الدالة إلى قائمة `tools`:

```python
    tools=[
        search_web,
        get_local_time,
        open_website,
        get_weather,  # <-- أضف اسم الدالة الجديدة هنا
    ],
```

#### الخطوة 3: معالجة تنفيذ الأداة داخل `AudioVideoLoop.receive_audio()`
ابحث عن القسم `# 1. Tool Call Execution` داخل دالة `receive_audio()` وأضف شرط `elif` باسم أداتك باستخدام `await asyncio.to_thread(...)`:

```python
if call.name == "search_web":
    query = call.args.get("query", "")
    result = await asyncio.to_thread(search_web, query)
elif call.name == "get_local_time":
    result = await asyncio.to_thread(get_local_time)
elif call.name == "open_website":
    URL = call.args.get("URL", "")
    result = await asyncio.to_thread(open_website, URL)
elif call.name == "get_weather":  # <-- أضف معالجة الأداة الجديدة هنا
    city = call.args.get("city", "")
    result = await asyncio.to_thread(get_weather, city)
else:
    result = f"Tool {call.name} not recognized."
```

> **تلميح:** تأكد من تطابق أسماء المعاملات داخل `call.args.get("...")` تماماً مع أسماء المعاملات التي عرّفتها في الخطوة 1.

---

### ⚙️ ملاحظات التخصيص
- **النموذج والصوت:** يمكنك تعديل قيمة `MODEL` (`"gemini-4-live"`) أو `voice_name` (`"Enceladus"`) داخل `CONFIG` حسب النموذج والصوت المتاحين لك.
- **موقع مواقيت الصلاة:** يمكنك تعديل `latitude` و `longitude` و `city` داخل دالة `get_prayer_times()` لتناسب مدينتك.
