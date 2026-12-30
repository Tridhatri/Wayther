"""
Wayther — sarvam_docs.py
Sarvam Document AI wrappers for scanning travel documents
(boarding passes, train tickets, hotel bookings).
"""

import asyncio
import io
import json
import os
import re
import time
import zipfile
from typing import Optional
import httpx
from dotenv import load_dotenv

load_dotenv()

API_KEY  = os.environ.get("SARVAM_API_KEY", "")
BASE_URL = "https://api.sarvam.ai"
HEADERS  = {"api-subscription-key": API_KEY}

TERMINAL_STATES = {"completed", "partially_completed", "failed", "rejected"}


async def _submit_parse_job(file_bytes: bytes, filename: str) -> str:
    """Submit a Document AI parse job, return job_id."""
    ext = filename.rsplit(".", 1)[-1].lower()
    mime_map = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}
    mime = mime_map.get(ext, "application/pdf")

    async with httpx.AsyncClient(timeout=60, headers=HEADERS) as client:
        r = await client.post(
            f"{BASE_URL}/doc-ai/v1/job/parse",
            files={"file": (filename, file_bytes, mime)},
        )
        r.raise_for_status()
        return r.json()["job_id"]


async def _poll_until_done(job_id: str, max_wait: int = 120) -> str:
    """
    Poll job status until terminal, then fetch and return parsed markdown text.
    """
    deadline = time.time() + max_wait
    async with httpx.AsyncClient(timeout=15, headers=HEADERS) as client:
        # 1. Poll status
        while time.time() < deadline:
            r = await client.get(f"{BASE_URL}/doc-ai/v1/job/{job_id}/status")
            r.raise_for_status()
            data = r.json()
            status = data.get("status", "").lower()
            if status in TERMINAL_STATES:
                break
            await asyncio.sleep(4)
        else:
            raise TimeoutError(f"Document AI job {job_id} timed out")

        if status in ("failed", "rejected"):
            raise RuntimeError(f"Document AI job {status}: {data}")

        # 2. Get download URL
        r = await client.get(f"{BASE_URL}/doc-ai/v1/job/{job_id}/download-url")
        r.raise_for_status()
        download_url = r.json().get("url") or r.json().get("download_url")

        if not download_url:
            raise RuntimeError(f"No download URL in response: {r.json()}")

        # 3. Download the ZIP
        r = await client.get(download_url)
        r.raise_for_status()

    # 4. Extract markdown from ZIP
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        md_files = [f for f in zf.namelist() if f.endswith(".md")]
        if md_files:
            return zf.read(md_files[0]).decode("utf-8", errors="replace")
        # Fallback: concatenate all text files
        text_parts = []
        for name in zf.namelist():
            if not name.endswith((".json", ".png", ".jpg")):
                try:
                    text_parts.append(zf.read(name).decode("utf-8", errors="replace"))
                except Exception:
                    pass
        return "\n\n".join(text_parts)


async def extract_travel_doc(file_bytes: bytes, filename: str) -> dict:
    """
    Scan a travel document (boarding pass, train ticket, hotel booking)
    and extract structured trip information using Document AI + LLM.

    Returns:
    {
      "origin":        str or None,
      "destination":   str or None,
      "travel_date":   str or None,
      "return_date":   str or None,
      "passenger":     str or None,
      "booking_ref":   str or None,
      "doc_type":      str,
      "raw":           str,
    }
    """
    # Step 1: Parse document to markdown via Sarvam Document AI
    job_id = await _submit_parse_job(file_bytes, filename)
    raw_text = await _poll_until_done(job_id)

    # Step 2: Use Sarvam LLM to extract structured fields from the markdown
    import sarvam_client as sarvam

    extraction_prompt = f"""Extract travel booking details from the following document text and return as JSON.

Document text:
{raw_text[:3000]}

Return ONLY valid JSON with these exact keys (use null if not found):
{{
  "origin": "departure city or station",
  "destination": "arrival city or destination",
  "travel_date": "YYYY-MM-DD",
  "return_date": "YYYY-MM-DD",
  "passenger": "passenger name",
  "booking_ref": "PNR or booking reference",
  "doc_type": "flight" or "train" or "hotel" or "unknown"
}}"""

    llm_response = await sarvam.chat_async(
        messages=[{"role": "user", "content": extraction_prompt}],
        system_prompt="You extract structured data from travel documents. Return only valid JSON.",
        max_tokens=300,
    )

    extracted = {
        "origin": None, "destination": None,
        "travel_date": None, "return_date": None,
        "passenger": None, "booking_ref": None,
        "doc_type": "unknown", "raw": raw_text,
    }

    try:
        match = re.search(r"\{.*\}", llm_response, re.DOTALL)
        if match:
            parsed = json.loads(match.group())
            for key in extracted:
                if key != "raw" and key in parsed and parsed[key] not in (None, "null", ""):
                    extracted[key] = parsed[key]
    except Exception:
        pass

    return extracted
