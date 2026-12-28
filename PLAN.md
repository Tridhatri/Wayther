# Project Plan — [Your Project Name]

## What We're Building
> One paragraph. What does this do? Who uses it? What problem does it solve?

---

## Sarvam Products Used

| Product | Use | Notes |
|---------|-----|-------|
| **Sarvam 105B** | [What LLM does in your app] | `sarvam-105b-conversations` |
| **Bulbul (TTS)** | [What TTS does in your app] | `bulbul:v3` or `bulbul:v4-flash` |
| **Saaras (STT)** | [What STT does in your app] | `saaras:v3` or `saaras:v4` (v4 for word timestamps) |

---

## Architecture

```
Browser / Mobile
├── Geolocation / MediaRecorder / WebSocket
└── frontend/index.html

FastAPI Backend
├── main.py           → WebSocket handler
├── sarvam_client.py  → LLM + TTS + STT wrappers
└── [your_logic].py   → App-specific logic

Tunnel
└── ngrok / cloudflared → HTTPS for mic + GPS on mobile
```

---

## User Flow

1. User opens app
2. ...
3. ...

---

## File Structure

```
project/
├── main.py               # FastAPI server + WebSocket
├── sarvam_client.py      # Sarvam API wrappers (LLM, TTS, STT)
├── [your_logic].py       # App-specific logic
├── frontend/
│   └── index.html        # UI (GPS / mic / audio / WebSocket)
├── .env                  # SARVAM_API_KEY (never commit)
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Language Support

Sarvam supports 11 Indian languages for TTS + STT:

| Code | Language | Female Speaker (bulbul:v4-flash) |
|------|----------|----------------------------------|
| en-IN | English | `neha` (bulbul:v3) |
| hi-IN | Hindi | `ritu_hi_conversation` |
| ta-IN | Tamil | `kavitha` (bulbul:v3) |
| te-IN | Telugu | `kavitha_te_conversation` |
| kn-IN | Kannada | `chaitra_kn_conversation` |
| ml-IN | Malayalam | `roopa` (bulbul:v3) |
| bn-IN | Bengali | `roopa_bn_conversational` |
| mr-IN | Marathi | `ishita_mr_conversational` |
| gu-IN | Gujarati | `pooja_gu_conversational` |
| pa-IN | Punjabi | `harpreet_pa_narration` |
| od-IN | Odia | `roopa` (bulbul:v3) |

---

## Credit Budget

| Product | Rate | Estimated Usage |
|---------|------|-----------------|
| Sarvam 105B | ~X credits / 1K tokens | [estimate] |
| Bulbul TTS | ~X credits / request | [estimate] |
| Saaras STT | ~X credits / sec audio | [estimate] |
| **Total per session** | | **~X credits** |
| **Sessions in budget** | | **~X sessions** |

---

## Build Checklist

- [ ] Core logic works end-to-end
- [ ] LLM prompt tuned for use case
- [ ] TTS voice and pace set correctly
- [ ] STT language_code matches user's language
- [ ] Mobile tested (iOS Safari via ngrok)
- [ ] README written
- [ ] Demo video recorded
