"""
Wayther — sarvam_docs.py
Sarvam Document AI wrappers for scanning travel documents
(boarding passes, train tickets, hotel bookings).
"""

import asyncio
import base64
import os
import time
from typing import Optional
import httpx
from dotenv import load_dotenv

load_dotenv()

API_KEY  = os.environ.get("SARVAM_API_KEY", "")
BASE_URL = "https://api.sarvam.ai"
HEADERS  = {"api-subscription-key": API_KEY}


def _encode_file(file_bytes: bytes, filename: str) -> dict:
    """Encode file bytes to base64 for Document AI submission."""
    ext = filename.rsplit(".", 1)[-1].lower()
    mime_map = {
        "pdf":  "application/pdf",
        "png":  "image/png",
        "jpg":  "image/jpeg",
        "jpeg": "image/jpeg",
        "webp": "image/webp",
    }
    mime = mime_map.get(ext, "application/octet-stream")
    b64  = base64.b64encode(file_bytes).decode()
    return {"data": b64, "mime_type": mime, "filename": filename}


async def _submit_doc_job(file_bytes: bytes, filename: str, prompt: str) -> str:
    """Submit a Document AI extract job, return request_id."""
    ext = filename.rsplit(".", 1)[-1].lower()
    mime_map = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg"}
    mime = mime_map.get(ext, "application/pdf")
    async with httpx.AsyncClient(timeout=60, headers=HEADERS) as client:
        r = await client.post(
            f"{BASE_URL}/doc-ai/v1/job/parse",
            files={"file": (filename, file_bytes, mime)},
        )
        r.raise_for_status()
        data = r.json()
        return data.get("request_id") or data.get("job_id") or data.get("id")


async def _poll_doc_job(request_id: str, max_wait: int = 90) -> dict:
    """Poll Document AI job until done, return result dict."""
    deadline = time.time() + max_wait
    async with httpx.AsyncClient(timeout=10, headers=HEADERS) as client:
        while time.time() < deadline:
            r = await client.get(f"{BASE_URL}/doc-ai/v1/job/{request_id}")
            r.raise_for_status()
            data = r.json()
            status = data.get("status", "").lower()
            if status in ("completed", "done", "success"):
                return data
            if status in ("failed", "error"):
                raise RuntimeError(f"Document AI job failed: {data.get('error')}")
            await asyncio.sleep(3)
    raise TimeoutError(f"Document AI job timed out after {max_wait}s")


async def extract_travel_doc(file_bytes: bytes, filename: str) -> dict:
    """
    Scan a travel document (boarding pass, train ticket, hotel booking)
    and extract structured trip information.

    Returns:
    {
      "origin":        str or None,
      "destination":   str or None,
      "travel_date":   str or None,   # ISO date YYYY-MM-DD
      "return_date":   str or None,
      "passenger":     str or None,
      "booking_ref":   str or None,
      "doc_type":      str,           # "flight" | "train" | "hotel" | "unknown"
      "raw":           str,           # full extracted text
    }
    """
    prompt = """Extract the following fields from this travel document and return as JSON:
- origin: departure city or station name (string or null)
- destination: arrival city or destination name (string or null)
- travel_date: date of travel in YYYY-MM-DD format (string or null)
- return_date: return/check-out date in YYYY-MM-DD format if present (string or null)
- passenger: passenger or guest name (string or null)
- booking_ref: booking reference, PNR, or reservation number (string or null)
- doc_type: one of "flight", "train", "hotel", or "unknown"

Return only valid JSON with these exact keys."""

    request_id = await _submit_doc_job(file_bytes, filename, prompt)
    result = await _poll_doc_job(request_id)

    # Parse endpoint returns text in various keys depending on API version
    raw_text = (
        result.get("text") or result.get("result") or
        result.get("output") or result.get("parsed_text") or
        result.get("content") or str(result)
    )

    # Try to parse the JSON the model returned
    import json, re
    extracted = {
        "origin": None, "destination": None,
        "travel_date": None, "return_date": None,
        "passenger": None, "booking_ref": None,
        "doc_type": "unknown", "raw": raw_text,
    }
    try:
        json_match = re.search(r"\{.*\}", raw_text, re.DOTALL)
        if json_match:
            parsed = json.loads(json_match.group())
            for key in extracted:
                if key != "raw" and key in parsed:
                    extracted[key] = parsed[key]
    except Exception:
        pass

    return extracted
