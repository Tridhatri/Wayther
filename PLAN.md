# Project Plan — Wayther

## What We're Building

Wayther is a voice-first, AI-native travel companion for Indian travelers. Users speak to it in any Indian language to get instant weather briefs for their destination, smart packing lists tuned to actual forecast data, and live group coordination with friends and family. It auto-detects the user's language, understands scanned travel documents (boarding passes, train tickets, hotel bookings), and responds with natural voice — no typing required. Built for the Indian traveler who moves between languages and cities constantly.

---

## Sarvam Products Used

| Product | Model / Endpoint | Use in Wayther |
|---------|-----------------|----------------|
| **Sarvam 105B** | `sarvam-105b-conversations` | Travel companion brain — interprets voice queries, generates weather briefs, packing lists, trip advice |
| **Bulbul TTS** | `bulbul:v4-flash` | Speaks responses back in user's language — weather summary, packing suggestions, group alerts |
| **Saaras STT** | `saaras:v4` | Transcribes push-to-talk voice input with word timestamps (for intent detection) |
| **STT-Translate** | `/speech-to-text-translate` | User speaks Hindi/Tamil/etc. → English transcript → processed by weather + LLM logic → response in their language |
| **Mayura (Translation)** | `/translate` | Translate weather alerts, packing tips, and AI responses into user's chosen language |
| **Language ID** | `/text-lid` | Auto-detect which Indian language the user spoke — no manual language picker needed |
| **Document AI** | `/doc-ai/v1/job` | Scan boarding passes, train tickets, hotel bookings → extract destination + dates → instantly trigger weather + packing |
| **Document Translation** | `/translate/document/jobs` | Translate scanned itineraries into user's preferred language |

---

## Architecture

```
Browser / Mobile
├── MediaRecorder (push-to-talk)
├── Camera / File upload (document scan)
├── Geolocation (group live location)
└── frontend/index.html

FastAPI Backend (main.py)
├── WebSocket /ws           → real-time voice + AI pipeline
├── POST /scan              → Document AI job trigger + polling
├── GET  /weather           → Open-Meteo fetch + cache
├── WebSocket /group/{id}   → group live location relay

Sarvam Integrations (sarvam_client.py + sarvam_docs.py)
├── STT (saaras:v4)         → transcribe voice
├── STT-Translate           → voice in Indian lang → English
├── Language ID             → auto-detect language
├── LLM (105B)              → travel companion intelligence
├── TTS (bulbul:v4-flash)   → speak responses
├── Translation (Mayura)    → localise output
└── Document AI             → parse travel documents

External APIs
└── Open-Meteo (free, no key) → current + hourly + 7-day forecast

Tunnel
└── ngrok / cloudflared → HTTPS for mic + GPS on mobile
```

---

## Core User Flows

### Flow 1 — Voice Weather + Smart Pack
1. User opens app, taps mic button
2. Speaks: *"Manali mein is weekend kaisa mausam rahega?"* (Hindi)
3. **Language ID** detects Hindi → **STT-Translate** transcribes + translates to English
4. Backend extracts destination ("Manali") + timeframe ("this weekend")
5. **Open-Meteo** fetches 7-day forecast for Manali
6. **Sarvam 105B** generates weather brief + packing list tailored to actual temperatures, rain, altitude
7. **Bulbul TTS** speaks the response back in Hindi
8. Packing checklist appears on screen, tappable to check off items

### Flow 2 — Document Scan → Auto Trip Setup
1. User taps "Scan booking" and photographs / uploads a train ticket or boarding pass
2. **Document AI** extracts: origin, destination, travel date, return date
3. App auto-fills destination + dates, immediately fetches weather for travel window
4. **Sarvam 105B** generates a full packing list for the trip duration + forecast
5. **Bulbul TTS** announces: *"Your trip to Goa is 4 days. It'll be 32°C and humid — here's what to pack."*
6. User can follow up by voice: *"Add sunscreen and mosquito repellent"*

### Flow 3 — Group Live Location
1. User creates a group, shares a 6-digit code
2. Members open the link, join the group session
3. All members' live locations are relayed via WebSocket and shown on a map
4. User taps mic: *"Set meeting point at the airport gate"*
5. LLM interprets, pins a meeting point, pushes update to all group members via WebSocket
6. **Bulbul TTS** announces the update to each member in their own language

---

## File Structure

```
Vaidar/
├── main.py                 # FastAPI server — WebSocket + REST endpoints
├── sarvam_client.py        # LLM, TTS, STT, STT-Translate, Language ID wrappers
├── sarvam_docs.py          # Document AI + Document Translation wrappers
├── weather.py              # Open-Meteo client (geocoding + forecast)
├── group.py                # Group session management + WebSocket relay
├── frontend/
│   └── index.html          # Full UI: voice button, weather cards, packing list, map, group
├── .env                    # SARVAM_API_KEY (never commit)
├── .env.example
├── .gitignore
├── requirements.txt
├── PLAN.md
└── README.md
```

---

## Language Support

Auto-detected via Sarvam Language ID. All 11 languages supported end-to-end (voice in → voice out):

| Code | Language | TTS Speaker |
|------|----------|-------------|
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

## AI Pipeline (per voice turn)

```
User speaks (push-to-talk)
        ↓
saaras:v4 STT  ──word timestamps──→ intent signals
        ↓
Language ID  →  detected_lang
        ↓
If non-English: STT-Translate → English text
        ↓
Intent classifier (LLM)
  ├── "weather query"     → Open-Meteo fetch → LLM brief
  ├── "packing request"   → Open-Meteo fetch → LLM packing list
  ├── "group action"      → group.py → WebSocket broadcast
  └── "document scan"     → Document AI → extract trip → weather + pack
        ↓
LLM response (English)
        ↓
Mayura Translation → detected_lang
        ↓
Bulbul TTS → audio sent to frontend
```

---

## Design System

| Token | Value |
|-------|-------|
| Primary | `#0B3D91` Cobalt |
| Secondary | `#4F9DD9` Sky Blue |
| Surface | `#A9D6F0` Light Blue |
| Background | `#E6F4FB` Ice Blue |
| White | `#F8FBFF` Mist |
| Heading font | Montserrat |
| Accent font | Playfair Display |
| Border radius | 16px (cards), 50% (mic button) |

---

## Build Checklist

### Backend
- [ ] `weather.py` — Open-Meteo geocoding + current + hourly + 7-day forecast
- [ ] `sarvam_client.py` — add Language ID + STT-Translate + Mayura translation
- [ ] `sarvam_docs.py` — Document AI job submit + poll + extract fields
- [ ] `main.py` — voice WebSocket pipeline with intent routing
- [ ] `main.py` — `/scan` endpoint for document upload
- [ ] `group.py` — group creation, join, live location WebSocket relay
- [ ] `main.py` — `/group/{id}` WebSocket for group

### Frontend
- [ ] Wayther design system (cobalt palette, fonts, cards)
- [ ] 4-tab navigation: Weather / Smart Pack / Group / Profile
- [ ] Voice push-to-talk button with waveform animation
- [ ] Weather cards (current + hourly + 7-day)
- [ ] Packing checklist UI (AI-generated, tappable)
- [ ] Document scan upload (camera + file)
- [ ] Group map with live pins + meeting point marker
- [ ] Language auto-detected, shown as chip

### Polish
- [ ] Mobile tested on iOS Safari via ngrok (mic + GPS)
- [ ] All 3 flows work end-to-end with voice
- [ ] Hindi demo script recorded
- [ ] README updated
- [ ] Demo video recorded
