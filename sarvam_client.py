"""
Sarvam AI — unified client wrapper
Covers the 3 core products: LLM (105B), TTS (Bulbul), STT (Saaras/Dictate)
Drop this file into any project and import what you need.
"""

import asyncio
import io
import os
from dotenv import load_dotenv
from sarvamai import SarvamAI

load_dotenv()

# ─── Init ─────────────────────────────────────────────────────────────────────

client = SarvamAI(api_subscription_key=os.environ["SARVAM_API_KEY"])

# ─── Language config ──────────────────────────────────────────────────────────
# Maps BCP-47 code → (female_tts_speaker, tts_model, display_name)
# Use bulbul:v4-flash for language-specific voices; bulbul:v3 for base voices.

LANGUAGE_CONFIG = {
    "en-IN": ("neha",                    "bulbul:v3",       "English"),
    "hi-IN": ("ritu_hi_conversation",    "bulbul:v4-flash", "Hindi"),
    "ta-IN": ("kavitha",                 "bulbul:v3",       "Tamil"),
    "te-IN": ("kavitha_te_conversation", "bulbul:v4-flash", "Telugu"),
    "kn-IN": ("chaitra_kn_conversation", "bulbul:v4-flash", "Kannada"),
    "ml-IN": ("roopa",                   "bulbul:v3",       "Malayalam"),
    "bn-IN": ("roopa_bn_conversational", "bulbul:v4-flash", "Bengali"),
    "mr-IN": ("ishita_mr_conversational","bulbul:v4-flash", "Marathi"),
    "gu-IN": ("pooja_gu_conversational", "bulbul:v4-flash", "Gujarati"),
    "pa-IN": ("harpreet_pa_narration",   "bulbul:v4-flash", "Punjabi"),
    "od-IN": ("roopa",                   "bulbul:v3",       "Odia"),
}

# ─── LLM ──────────────────────────────────────────────────────────────────────

def chat(messages: list, system_prompt: str = None, max_tokens: int = 200) -> str:
    """
    Call Sarvam 105B for chat completions.

    messages: list of {"role": "user"/"assistant", "content": "..."}
    Returns the assistant reply as a string.
    """
    full_messages = []
    if system_prompt:
        full_messages.append({"role": "system", "content": system_prompt})
    full_messages.extend(messages)

    response = client.chat.completions(
        model="sarvam-105b-conversations",
        messages=full_messages,
        max_tokens=max_tokens,
    )
    return response.choices[0].message.content


async def chat_async(messages: list, system_prompt: str = None, max_tokens: int = 200) -> str:
    """Async version — runs chat() in a thread to avoid blocking the event loop."""
    return await asyncio.to_thread(chat, messages, system_prompt, max_tokens)


# ─── TTS ──────────────────────────────────────────────────────────────────────

def text_to_speech(
    text: str,
    language_code: str = "en-IN",
    speaker: str = None,
    pace: float = 1.0,
) -> str:
    """
    Convert text to speech using Sarvam Bulbul.

    Returns base64-encoded WAV audio string (ready to embed as data URI).
    If speaker is None, picks the default female speaker for the language.
    """
    cfg = LANGUAGE_CONFIG.get(language_code, LANGUAGE_CONFIG["en-IN"])
    resolved_speaker = speaker or cfg[0]
    model = cfg[1]

    response = client.text_to_speech.convert(
        text=text,
        language_code=language_code,
        speaker=resolved_speaker,
        model=model,
        pace=pace,
    )
    return response.audios[0]  # already base64-encoded


async def text_to_speech_async(
    text: str,
    language_code: str = "en-IN",
    speaker: str = None,
    pace: float = 1.0,
) -> str:
    """Async version of text_to_speech."""
    return await asyncio.to_thread(text_to_speech, text, language_code, speaker, pace)


# ─── STT ──────────────────────────────────────────────────────────────────────

def speech_to_text(
    audio_bytes: bytes,
    language_code: str = "en-IN",
    codec: str = "webm",
    word_timestamps: bool = False,
):
    """
    Transcribe audio using Sarvam Saaras (Dictate).

    audio_bytes: raw audio bytes (webm from browser MediaRecorder, wav, mp3, etc.)
    codec: "webm", "wav", "mp3", "ogg", etc.
    word_timestamps: if True, returns (transcript, words_list) instead of just transcript.
                     words_list items have .text, .start, .end attributes.
                     Requires model saaras:v4.

    Returns: transcript string, or (transcript, words) if word_timestamps=True.
    """
    model = "saaras:v4" if word_timestamps else "saaras:v3"
    audio_file = io.BytesIO(audio_bytes)
    audio_file.name = f"audio.{codec}"

    response = client.speech_to_text.transcribe(
        file=audio_file,
        model=model,
        language_code=language_code,
        input_audio_codec=codec,
        with_timestamps=word_timestamps,
        timestamp_granularity="word" if word_timestamps else None,
    )

    if word_timestamps:
        return response.transcript, response.words or []
    return response.transcript


async def speech_to_text_async(
    audio_bytes: bytes,
    language_code: str = "en-IN",
    codec: str = "webm",
    word_timestamps: bool = False,
):
    """Async version of speech_to_text."""
    return await asyncio.to_thread(
        speech_to_text, audio_bytes, language_code, codec, word_timestamps
    )


# ─── STT-Translate ────────────────────────────────────────────────────────────

def speech_to_text_translate(audio_bytes: bytes, codec: str = "webm") -> str:
    """
    Transcribe audio in any Indian language and translate directly to English.
    Returns English transcript string.
    """
    import httpx
    audio_file = io.BytesIO(audio_bytes)
    audio_file.name = f"audio.{codec}"
    r = httpx.post(
        "https://api.sarvam.ai/speech-to-text-translate",
        headers={"api-subscription-key": os.environ["SARVAM_API_KEY"]},
        files={"file": (audio_file.name, audio_file, f"audio/{codec}")},
        data={"model": "saaras:v2"},
        timeout=30,
    )
    r.raise_for_status()
    return r.json().get("transcript", "")


async def speech_to_text_translate_async(audio_bytes: bytes, codec: str = "webm") -> str:
    """Async version of speech_to_text_translate."""
    return await asyncio.to_thread(speech_to_text_translate, audio_bytes, codec)


# ─── Language ID ──────────────────────────────────────────────────────────────

def detect_language(text: str) -> str:
    """
    Identify the language of input text.
    Returns BCP-47 language code e.g. "hi-IN", "ta-IN", "en-IN".
    Falls back to "en-IN" on error.
    """
    import httpx
    try:
        r = httpx.post(
            "https://api.sarvam.ai/text-lid",
            headers={
                "api-subscription-key": os.environ["SARVAM_API_KEY"],
                "Content-Type": "application/json",
            },
            json={"input": text},
            timeout=10,
        )
        r.raise_for_status()
        return r.json().get("language_code", "en-IN")
    except Exception:
        return "en-IN"


async def detect_language_async(text: str) -> str:
    """Async version of detect_language."""
    return await asyncio.to_thread(detect_language, text)


# ─── Translation (Mayura) ─────────────────────────────────────────────────────

def translate(text: str, target_language_code: str, source_language_code: str = "en-IN") -> str:
    """
    Translate text using Sarvam Mayura.
    Returns translated string, or original text if same language or error.
    """
    import httpx
    if source_language_code == target_language_code:
        return text
    try:
        r = httpx.post(
            "https://api.sarvam.ai/translate",
            headers={
                "api-subscription-key": os.environ["SARVAM_API_KEY"],
                "Content-Type": "application/json",
            },
            json={
                "input":                text,
                "source_language_code": source_language_code,
                "target_language_code": target_language_code,
                "speaker_gender":       "Female",
                "mode":                 "formal",
                "model":                "mayura:v1",
                "enable_preprocessing": True,
            },
            timeout=15,
        )
        r.raise_for_status()
        return r.json().get("translated_text", text)
    except Exception:
        return text


async def translate_async(
    text: str,
    target_language_code: str,
    source_language_code: str = "en-IN",
) -> str:
    """Async version of translate."""
    return await asyncio.to_thread(translate, text, target_language_code, source_language_code)
