"""
Sarvam AI — FastAPI + WebSocket starter template

Handles:
  - Serving a frontend (frontend/index.html)
  - WebSocket connection for real-time LLM + TTS + STT
  - Binary audio (from browser MediaRecorder) → STT
  - Text messages (JSON) → LLM → TTS → response

Replace the placeholder logic in the WebSocket handler with your app logic.
"""

import json
import os
import logging

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

import sarvam_client as sarvam

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("app")

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.mount("/static", StaticFiles(directory="frontend"), name="static")

# Conversation history per session (in-memory; use Redis for multi-user)
SYSTEM_PROMPT = "You are a helpful assistant. Keep responses concise."


@app.get("/")
async def root():
    with open("frontend/index.html") as f:
        return HTMLResponse(f.read())


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    log.info("[WS] Client connected")

    history = []
    language = "en-IN"
    pending_duration = 0.0  # recording duration sent before audio bytes

    try:
        while True:
            message = await websocket.receive()

            if message["type"] != "websocket.receive":
                continue

            try:
                # ── Binary: audio bytes from MediaRecorder ──────────────────
                if message.get("bytes"):
                    audio_bytes = message["bytes"]
                    log.info(f"[STT] {len(audio_bytes)} bytes, {pending_duration:.1f}s")

                    transcript, words = await sarvam.speech_to_text_async(
                        audio_bytes,
                        language_code=language,
                        codec="webm",
                        word_timestamps=True,
                    )
                    log.info(f"[STT] '{transcript}'")

                    if not transcript.strip():
                        await websocket.send_json({"type": "status", "text": "Didn't catch that — try again"})
                        continue

                    # LLM response
                    history.append({"role": "user", "content": transcript})
                    reply = await sarvam.chat_async(history, system_prompt=SYSTEM_PROMPT)
                    history.append({"role": "assistant", "content": reply})
                    log.info(f"[LLM] {reply}")

                    # TTS
                    audio_b64 = await sarvam.text_to_speech_async(reply, language_code=language, pace=1.2)
                    log.info(f"[TTS] {len(audio_b64)} chars")

                    await websocket.send_json({
                        "type": "reply",
                        "text": reply,
                        "audio": audio_b64,
                        "transcript": transcript,
                    })

                # ── Text: JSON control messages ──────────────────────────────
                elif message.get("text"):
                    data = json.loads(message["text"])
                    msg_type = data.get("type")

                    if msg_type == "start":
                        language = data.get("language", "en-IN")
                        log.info(f"[START] language={language}")

                    elif msg_type == "recording_meta":
                        pending_duration = data.get("duration_s", 0.0)

                    elif msg_type == "message":
                        # Plain text message (no audio)
                        text = data.get("text", "")
                        history.append({"role": "user", "content": text})
                        reply = await sarvam.chat_async(history, system_prompt=SYSTEM_PROMPT)
                        history.append({"role": "assistant", "content": reply})
                        audio_b64 = await sarvam.text_to_speech_async(reply, language_code=language)
                        await websocket.send_json({"type": "reply", "text": reply, "audio": audio_b64})

            except Exception as e:
                log.error(f"[ERR] {e}")
                await websocket.send_json({"type": "error", "text": str(e)[:120]})

    except (WebSocketDisconnect, RuntimeError):
        log.info("[WS] Client disconnected")
