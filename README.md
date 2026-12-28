# Sarvam AI — Project Template

A minimal, production-ready starter for voice AI apps using Sarvam's APIs.
Includes LLM (105B), TTS (Bulbul), STT (Saaras/Dictate), FastAPI WebSocket backend,
and a mobile-ready frontend with mic recording and audio playback.

## Quickstart

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Set your API key
cp .env.example .env
# edit .env and add your SARVAM_API_KEY

# 3. Run the server
uvicorn main:app --host 0.0.0.0 --port 8000 --reload

# 4. Open in browser
open http://localhost:8000

# 5. For iPhone / mobile (needs HTTPS for mic + GPS)
ngrok http 8000
# open the https://xxxx.ngrok-free.dev URL on your phone
```

## Project Structure

```
├── main.py              # FastAPI server + WebSocket handler
├── sarvam_client.py     # LLM / TTS / STT wrappers — start here
├── frontend/
│   └── index.html       # Mobile-ready UI with mic + audio
├── PLAN.md              # Project planning template
├── .env.example         # Copy to .env and add your key
└── requirements.txt
```

## Using sarvam_client.py

```python
import sarvam_client as sarvam

# LLM
reply = sarvam.chat(
    messages=[{"role": "user", "content": "Hello!"}],
    system_prompt="You are a helpful assistant.",
)

# TTS — returns base64 WAV string
audio_b64 = sarvam.text_to_speech("Hello!", language_code="hi-IN")

# STT — returns transcript string
transcript = sarvam.speech_to_text(audio_bytes, language_code="en-IN", codec="webm")

# STT with word-level timestamps (for breathlessness, pacing analysis, etc.)
transcript, words = sarvam.speech_to_text(audio_bytes, word_timestamps=True)
# words[i].text, words[i].start, words[i].end  (seconds)

# All functions have async versions too:
reply = await sarvam.chat_async(messages, system_prompt=...)
audio = await sarvam.text_to_speech_async(text, language_code="ta-IN")
```

## Supported Languages

en-IN · hi-IN · ta-IN · te-IN · kn-IN · ml-IN · bn-IN · mr-IN · gu-IN · pa-IN · od-IN

Default female speakers are pre-configured per language in `LANGUAGE_CONFIG`.

## WebSocket Protocol

The frontend communicates with the backend over a single WebSocket at `/ws`.

**Frontend → Backend:**
| Message | Format | Description |
|---------|--------|-------------|
| Start session | `{"type":"start","language":"en-IN"}` | Sent on connect |
| Recording metadata | `{"type":"recording_meta","duration_s":3.2}` | Sent before audio bytes |
| Audio | `ArrayBuffer` (binary) | Raw webm audio from MediaRecorder |
| Text message | `{"type":"message","text":"..."}` | Optional: text without audio |

**Backend → Frontend:**
| Message | Format | Description |
|---------|--------|-------------|
| Reply | `{"type":"reply","text":"...","audio":"<b64>","transcript":"..."}` | LLM reply + TTS audio |
| Status | `{"type":"status","text":"..."}` | Info/error message |

## Get Your API Key

https://dashboard.sarvam.ai → API Keys
