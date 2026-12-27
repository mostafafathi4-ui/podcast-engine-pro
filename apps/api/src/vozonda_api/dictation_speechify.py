"""English Speechify dictation. Audio is streamed once; only final text is returned."""

from __future__ import annotations

import asyncio
import json
import urllib.parse
import urllib.request
from collections.abc import AsyncIterable
from contextlib import suppress

from .render_speechify import option


def socket_url(formatting_style: str = "formal") -> str:
    if formatting_style not in ("formal", "casual", "very_casual"):
        raise ValueError("invalid formatting_style")
    model = option("DICTATION_MODEL")
    if not model:
        raise ValueError("SPEECHIFY_DICTATION_MODEL is not configured")
    return "wss://api.speechify.ai/v1/audio/dictation/ws?" + urllib.parse.urlencode({
        "model": model, "input_format": "pcm_16000", "formatting_style": formatting_style,
    })


def mint_client_secret(formatting_style: str = "formal") -> dict:
    url = socket_url(formatting_style)
    key = option("API_KEY")
    if not key:
        raise ValueError("SPEECHIFY_API_KEY is not configured")
    req = urllib.request.Request(
        "https://api.speechify.ai/v1/auth/client-secrets",
        data=json.dumps({"scopes": ["audio:dictation"], "expires_in_seconds": 60}).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as response:
        data = json.load(response)
    if not isinstance(data.get("value"), str) or not data["value"]:
        raise ValueError("Speechify did not return a client secret")
    return {"value": data["value"], "expires_in_seconds": data["expires_in_seconds"], "url": url}


async def transcribe_pcm(audio: AsyncIterable[bytes], *, formatting_style: str = "formal") -> str:
    """Stream captured s16le mono 16kHz frames; caller controls capture pacing.

    Limits one session to 120 seconds of audio, never reconnects or retries.
    Empty/partial transcripts are never substituted for a missing final event.
    """
    from websockets.asyncio.client import connect

    key = option("API_KEY")
    if not key:
        raise ValueError("SPEECHIFY_API_KEY is not configured")
    async with asyncio.timeout(150), connect(
        socket_url(formatting_style), additional_headers={"Authorization": f"Bearer {key}"},
        open_timeout=20, max_size=2**20,
    ) as ws:
        async def send() -> None:
            total = 0
            async for frame in audio:
                if not isinstance(frame, bytes) or len(frame) % 2 or len(frame) > 256 * 1024:
                    raise ValueError("audio frames must be even-length s16le bytes, at most 256 KiB")
                total += len(frame)
                if total > 16000 * 2 * 120:
                    raise ValueError("dictation is limited to 120 seconds")
                if frame:
                    await ws.send(frame)
            await ws.send(json.dumps({"type": "input.close"}))

        async def receive() -> str:
            async for message in ws:
                event = json.loads(message)
                if event.get("type") == "dictation.done":
                    if not isinstance(event.get("text"), str):
                        raise RuntimeError("invalid dictation.done text")
                    return event["text"]
                if event.get("type") == "dictation.error":
                    raise RuntimeError("Speechify dictation failed; no final text, do not retry automatically")
            raise RuntimeError("Speechify closed without dictation.done; outcome UNKNOWN")

        sender = asyncio.create_task(send())
        receiver = asyncio.create_task(receive())
        try:
            finished, _ = await asyncio.wait((sender, receiver), return_when=asyncio.FIRST_COMPLETED)
            if sender in finished:
                await sender  # Surface capture or send failures immediately.
            return await receiver
        finally:
            for task in (sender, receiver):
                task.cancel()
            for task in (sender, receiver):
                with suppress(asyncio.CancelledError, Exception):
                    await task
