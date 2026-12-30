"""
Wayther — main.py
FastAPI backend:
  - WebSocket /ws        : voice AI pipeline (STT → intent → weather → LLM → TTS)
  - POST /scan           : document scan (Document AI → extract trip → weather + packing)
  - WebSocket /group/{id}: group live location relay
"""

import asyncio
import json
import os
import logging
import re
import uuid
from typing import Dict, Set

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File, Form
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

import sarvam_client as sarvam
import sarvam_docs as docs
from weather import get_forecast

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("wayther")

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.mount("/static", StaticFiles(directory="frontend"), name="static")

# ─── Group state ──────────────────────────────────────────────────────────────
groups: Dict[str, Set[WebSocket]] = {}

# ─── Prompts ──────────────────────────────────────────────────────────────────
SYSTEM_PROMPT = """You are Wayther, a friendly AI travel companion for Indian travelers.
You help with:
1. Weather information and forecasts for destinations
2. Smart packing lists based on actual weather forecasts
3. Travel tips and advice
4. Group trip coordination

When weather data is provided in the context, use it to give specific, accurate advice.
For packing lists, be practical and specific — mention actual temperatures, rain days, UV index.
Keep responses concise and conversational (2-4 sentences max for voice).
Always be warm, helpful, and use simple language."""

PACKING_PROMPT = """You are Wayther's packing assistant. Given weather forecast data for a trip, generate a practical packing list.

Format your response as JSON with this structure:
{
  "summary": "One sentence about the weather",
  "categories": [
    { "name": "Clothing", "items": ["item 1", "item 2"] },
    { "name": "Essentials", "items": [] },
    { "name": "Weather Gear", "items": [] }
  ],
  "voice_summary": "2-3 sentence spoken summary of what to pack and why"
}

Base the list strictly on the weather data provided. Be specific (e.g. "light jacket for evenings" not just "jacket")."""


# ─── Helpers ──────────────────────────────────────────────────────────────────

def extract_destination(text: str) -> str | None:
    result = sarvam.chat(
        messages=[{"role": "user", "content": text}],
        system_prompt=(
            "Extract the travel destination city or place name from the user's message. "
            "Reply with ONLY the place name, nothing else. "
            "If no destination is mentioned, reply with NONE."
        ),
        max_tokens=20,
    )
    result = result.strip()
    return None if result.upper() == "NONE" else result


def classify_intent(text: str) -> str:
    result = sarvam.chat(
        messages=[{"role": "user", "content": text}],
        system_prompt=(
            "Classify this travel assistant query into exactly one category:\n"
            "- weather: asking about weather, temperature, forecast, rain, climate\n"
            "- packing: asking what to pack, bring, carry, wear, luggage\n"
            "- group: group, location, where is, meeting point, share location\n"
            "- chat: anything else\n"
            "Reply with ONLY the category word."
        ),
        max_tokens=10,
    )
    intent = result.strip().lower()
    return intent if intent in ("weather", "packing", "group", "chat") else "chat"


# ─── Root ─────────────────────────────────────────────────────────────────────

@app.get("/")
async def root():
    with open("frontend/index.html") as f:
        return HTMLResponse(f.read())


# ─── Voice WebSocket ──────────────────────────────────────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    log.info("[WS] Client connected")

    history = []
    language = "en-IN"
    pending_duration = 0.0
    pending_codec = "webm"

    try:
        while True:
            message = await websocket.receive()
            if message["type"] != "websocket.receive":
                continue

            try:
                # ── Binary: audio bytes ──────────────────────────────────────
                if message.get("bytes"):
                    audio_bytes = message["bytes"]
                    log.info(f"[STT] {len(audio_bytes)} bytes, {pending_duration:.1f}s, codec={pending_codec}")

                    if language == "en-IN":
                        result = await sarvam.speech_to_text_async(
                            audio_bytes, language_code=language,
                            codec=pending_codec, word_timestamps=True,
                        )
                        transcript, _ = result if isinstance(result, tuple) else (result, [])
                        english_text = transcript
                    else:
                        english_text = await sarvam.speech_to_text_translate_async(audio_bytes, codec=pending_codec)
                        transcript = await sarvam.speech_to_text_async(
                            audio_bytes, language_code=language, codec=pending_codec
                        )
                        if isinstance(transcript, tuple):
                            transcript = transcript[0]

                    log.info(f"[STT] transcript='{transcript}' english='{english_text}'")

                    if not english_text.strip():
                        await websocket.send_json({"type": "status", "text": "Didn't catch that — try again"})
                        continue

                    intent = classify_intent(english_text)
                    log.info(f"[INTENT] {intent}")

                    reply_en = ""
                    extra = {}

                    if intent in ("weather", "packing", "chat"):
                        destination = extract_destination(english_text)
                        log.info(f"[DEST] {destination}")

                        if destination and intent in ("weather", "packing"):
                            # Send destination detected — frontend will show confirmation banner
                            await websocket.send_json({
                                "type": "destination_detected",
                                "destination": destination,
                                "original_query": english_text,
                            })
                            # Also fetch weather + packing immediately (no need to wait for confirm)
                            await websocket.send_json({"type": "status", "text": f"Getting weather for {destination}…"})
                            forecast = await get_forecast(destination)

                            if not forecast:
                                reply_en = f"I couldn't find {destination}. Could you try a different city name?"
                            else:
                                # Always do both weather brief + packing list together
                                context = f"Weather data: {forecast['summary']}\n\nUser asked: {english_text}"
                                reply_en = await sarvam.chat_async(
                                    [{"role": "user", "content": context}],
                                    system_prompt=SYSTEM_PROMPT,
                                    max_tokens=200,
                                )
                                history.append({"role": "user", "content": english_text})
                                history.append({"role": "assistant", "content": reply_en})

                                # Generate packing list in parallel
                                await websocket.send_json({"type": "status", "text": "Generating packing list…"})
                                packing_context = (
                                    f"Trip to {destination}. User asked: {english_text}\n"
                                    f"Weather: {forecast['summary']}\n"
                                    f"Daily: {json.dumps(forecast['daily'])}"
                                )
                                packing_json = await sarvam.chat_async(
                                    [{"role": "user", "content": packing_context}],
                                    system_prompt=PACKING_PROMPT,
                                    max_tokens=600,
                                )
                                try:
                                    match = re.search(r"\{.*\}", packing_json, re.DOTALL)
                                    packing_data = json.loads(match.group()) if match else {}
                                except Exception:
                                    packing_data = {}

                                extra = {"weather": forecast, "packing": packing_data, "destination": destination}
                        else:
                            history.append({"role": "user", "content": english_text})
                            reply_en = await sarvam.chat_async(history, system_prompt=SYSTEM_PROMPT, max_tokens=200)
                            history.append({"role": "assistant", "content": reply_en})
                    else:
                        history.append({"role": "user", "content": english_text})
                        reply_en = await sarvam.chat_async(history, system_prompt=SYSTEM_PROMPT, max_tokens=200)
                        history.append({"role": "assistant", "content": reply_en})

                    reply_local = await sarvam.translate_async(reply_en, target_language_code=language) if language != "en-IN" else reply_en
                    log.info(f"[LLM] {reply_en}")

                    audio_b64 = await sarvam.text_to_speech_async(reply_local, language_code=language, pace=1.1)
                    log.info(f"[TTS] {len(audio_b64)} chars")

                    await websocket.send_json({
                        "type":       "reply",
                        "text":       reply_local,
                        "text_en":    reply_en,
                        "audio":      audio_b64,
                        "transcript": transcript if isinstance(transcript, str) else "",
                        "intent":     intent,
                        **extra,
                    })

                # ── Text: JSON control messages ──────────────────────────────
                elif message.get("text"):
                    data = json.loads(message["text"])
                    msg_type = data.get("type")

                    if msg_type == "start":
                        language = data.get("language", "en-IN")
                        log.info(f"[START] language={language}")
                        await websocket.send_json({
                            "type": "status",
                            "text": "Connected to Wayther. Ask me about weather or packing!"
                        })

                    elif msg_type == "recording_meta":
                        pending_duration = data.get("duration_s", 0.0)
                        pending_codec = data.get("codec", "webm")

                    elif msg_type == "message":
                        text = data.get("text", "")
                        history.append({"role": "user", "content": text})
                        reply_en = await sarvam.chat_async(history, system_prompt=SYSTEM_PROMPT, max_tokens=200)
                        history.append({"role": "assistant", "content": reply_en})
                        reply_local = await sarvam.translate_async(reply_en, target_language_code=language) if language != "en-IN" else reply_en
                        audio_b64 = await sarvam.text_to_speech_async(reply_local, language_code=language)
                        await websocket.send_json({"type": "reply", "text": reply_local, "audio": audio_b64})

                    elif msg_type == "weather_request" or msg_type == "confirm_destination":
                        destination = data.get("destination", "")
                        if destination:
                            await websocket.send_json({"type": "status", "text": f"Fetching weather for {destination}…"})
                            forecast = await get_forecast(destination)
                            if forecast:
                                await websocket.send_json({"type": "status", "text": "Generating packing list…"})
                                packing_context = (
                                    f"Trip to {destination}.\n"
                                    f"Weather: {forecast['summary']}\n"
                                    f"Daily: {json.dumps(forecast['daily'])}"
                                )
                                # Build voice reply + packing list concurrently
                                voice_context = (
                                    f"User confirmed they're planning a trip to {destination}. "
                                    f"Weather: {forecast['summary']}"
                                )
                                reply_en, packing_json = await asyncio.gather(
                                    sarvam.chat_async(
                                        [{"role": "user", "content": voice_context}],
                                        system_prompt=SYSTEM_PROMPT,
                                        max_tokens=150,
                                    ),
                                    sarvam.chat_async(
                                        [{"role": "user", "content": packing_context}],
                                        system_prompt=PACKING_PROMPT,
                                        max_tokens=600,
                                    ),
                                )
                                try:
                                    match = re.search(r"\{.*\}", packing_json, re.DOTALL)
                                    packing_data = json.loads(match.group()) if match else {}
                                except Exception:
                                    packing_data = {}

                                reply_local = await sarvam.translate_async(reply_en, target_language_code=language) if language != "en-IN" else reply_en
                                audio_b64   = await sarvam.text_to_speech_async(reply_local, language_code=language, pace=1.1)

                                await websocket.send_json({
                                    "type":        "reply",
                                    "text":        reply_local,
                                    "text_en":     reply_en,
                                    "audio":       audio_b64,
                                    "weather":     forecast,
                                    "packing":     packing_data,
                                    "destination": destination,
                                })
                            else:
                                await websocket.send_json({"type": "status", "text": f"Could not find weather for {destination}"})

            except Exception as e:
                log.error(f"[ERR] {e}", exc_info=True)
                await websocket.send_json({"type": "error", "text": str(e)[:200]})

    except (WebSocketDisconnect, RuntimeError):
        log.info("[WS] Client disconnected")


# ─── Document Scan ────────────────────────────────────────────────────────────

@app.post("/scan")
async def scan_document(
    file: UploadFile = File(...),
    language: str = Form(default="en-IN"),
):
    """Scan a travel document → extract trip info → weather forecast → voice announcement."""
    try:
        file_bytes = await file.read()
        log.info(f"[SCAN] {file.filename} ({len(file_bytes)} bytes)")

        trip = await docs.extract_travel_doc(file_bytes, file.filename or "document.pdf")
        log.info(f"[SCAN] extracted: {trip}")

        result = {"trip": trip}

        if trip.get("destination"):
            forecast = await get_forecast(trip["destination"])
            if forecast:
                result["weather"] = forecast
                date_str = f" on {trip['travel_date']}" if trip.get("travel_date") else ""
                context = (
                    f"I scanned a {trip.get('doc_type', 'travel')} document. "
                    f"Trip to {trip['destination']}{date_str}. "
                    f"Weather: {forecast['summary']}"
                )
                reply_en = await sarvam.chat_async(
                    [{"role": "user", "content": f"Announce this trip and give a quick weather + packing heads-up: {context}"}],
                    system_prompt=SYSTEM_PROMPT,
                    max_tokens=150,
                )
                reply_local = await sarvam.translate_async(reply_en, target_language_code=language) if language != "en-IN" else reply_en
                audio_b64 = await sarvam.text_to_speech_async(reply_local, language_code=language, pace=1.1)
                result["announcement"] = reply_local
                result["audio"] = audio_b64

        return result

    except Exception as e:
        log.error(f"[SCAN ERR] {e}", exc_info=True)
        return {"error": str(e)}


# ─── Group Live Location ──────────────────────────────────────────────────────

@app.get("/group/new")
async def create_group():
    """Create a new group session, return 6-char code."""
    group_id = str(uuid.uuid4())[:6].upper()
    groups[group_id] = set()
    log.info(f"[GROUP] Created {group_id}")
    return {"group_id": group_id}


@app.websocket("/group/{group_id}")
async def group_websocket(websocket: WebSocket, group_id: str):
    """Relay location + meeting point messages to all group members."""
    await websocket.accept()
    group_id = group_id.upper()
    if group_id not in groups:
        groups[group_id] = set()
    groups[group_id].add(websocket)
    log.info(f"[GROUP] {group_id} joined ({len(groups[group_id])} members)")
    await _broadcast_group(group_id, {"type": "member_joined", "count": len(groups[group_id])}, exclude=None)

    try:
        while True:
            message = await websocket.receive()
            if message["type"] != "websocket.receive":
                continue
            if message.get("text"):
                data = json.loads(message["text"])
                await _broadcast_group(group_id, data, exclude=websocket)
    except (WebSocketDisconnect, RuntimeError):
        groups[group_id].discard(websocket)
        log.info(f"[GROUP] {group_id} left ({len(groups[group_id])} remaining)")
        await _broadcast_group(group_id, {"type": "member_left", "count": len(groups[group_id])}, exclude=None)


async def _broadcast_group(group_id: str, data: dict, exclude: WebSocket | None):
    dead = set()
    for ws in list(groups.get(group_id, set())):
        if ws is exclude:
            continue
        try:
            await ws.send_json(data)
        except Exception:
            dead.add(ws)
    groups.get(group_id, set()).difference_update(dead)
