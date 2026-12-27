"""Fish ASR backend and scoped browser token minting. Final committed turns only."""
from __future__ import annotations

import asyncio
import json
import urllib.parse
import urllib.request
from collections.abc import AsyncIterable
from contextlib import suppress

from .render_fish import BASE, option


def socket_url() -> str:
    model = option("ASR_MODEL")
    if not model or not all(c.isalnum() or c in "._-" for c in model):
        raise ValueError("configure a valid FISH_ASR_MODEL")
    return "wss://api.fish.audio/v1/asr/realtime?" + urllib.parse.urlencode({"model": model})


def mint_client_token() -> dict:
    url = socket_url()
    key = option("API_KEY")
    origins = json.loads(option("ALLOWED_ORIGINS", "[]"))
    if not key or not isinstance(origins, list) or not origins:
        raise ValueError("FISH_API_KEY and FISH_ALLOWED_ORIGINS are required for browser tokens")
    for origin in origins:
        parsed = urllib.parse.urlsplit(origin)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password
                or parsed.path or parsed.query or parsed.fragment or "*" in origin):
            raise ValueError("FISH_ALLOWED_ORIGINS must contain exact HTTP origins")
    req = urllib.request.Request(BASE + "/v1/auth/tokens", data=json.dumps({"scopes": ["stt:write"],
        "ttl_seconds": 60, "single_use": True, "max_session_duration_seconds": 120,
        "allowed_origins": origins}).encode(), headers={"Authorization": "Bearer " + key,
        "Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as response:
        result = json.load(response)
    if not isinstance(result.get("token"), str) or not result["token"].startswith("ek-fish-"):
        raise RuntimeError("Fish returned no ephemeral token")
    return {"token": result["token"], "expires_in": result["expires_in"], "url": url,
            "subprotocol": "bearer", "encoding": "msgpack"}


async def transcribe_pcm(audio: AsyncIterable[bytes], *, language: str = "fa", mode: str = "manual") -> str:
    import msgpack  # type: ignore[import-untyped]
    from websockets.asyncio.client import connect

    if mode not in ("auto", "vad", "manual"):
        raise ValueError("Fish ASR mode must be auto, vad or manual")
    key = option("API_KEY")
    if not key:
        raise ValueError("FISH_API_KEY is required")
    config = {"type": "config", "audio": {"format": "pcm_s16le", "sample_rate": 16000, "channels": 1},
              "turn_detection": {"mode": mode}, "results": {"drafts": True, "diarize": False, "tag_audio_events": False}}
    if language and language != "auto":
        config["language_hints"] = [language]
    async with asyncio.timeout(120), connect(socket_url(), additional_headers={"Authorization": "Bearer " + key},
                                             open_timeout=15, max_size=2**20) as ws:
        def decode(message) -> dict:
            if not isinstance(message, bytes):
                raise TypeError("Fish ASR expected binary MessagePack")
            return msgpack.unpackb(message, raw=False)

        await ws.send(msgpack.packb(config, use_bin_type=True))
        started = decode(await ws.recv())
        if started.get("type") != "session_started":
            raise RuntimeError("Fish ASR did not start; no automatic retry")
        if started.get("config", {}).get("model") != option("ASR_MODEL"):
            raise RuntimeError("Fish ASR served an unexpected model; session stopped")

        async def send() -> None:
            total = 0
            async for frame in audio:
                if not isinstance(frame, bytes) or len(frame) % 2 or len(frame) > 256 * 1024:
                    raise ValueError("Fish ASR needs even-length mono PCM frames, at most 256 KiB")
                total += len(frame)
                if total > 16000 * 2 * 110:
                    raise ValueError("Fish ASR input is limited to 110 seconds")
                if frame:
                    await ws.send(msgpack.packb({"type": "audio", "data": frame}, use_bin_type=True))
            await ws.send(msgpack.packb({"type": "audio_done"}, use_bin_type=True))

        async def receive() -> str:
            turns: dict[int, str] = {}
            async for message in ws:
                event = decode(message)
                if event.get("type") == "committed":
                    if event.get("degraded"):
                        raise RuntimeError("Fish ASR degraded final result; no automatic retry")
                    if not isinstance(event.get("text"), str):
                        raise RuntimeError("Fish ASR invalid final text")
                    if event.get("user_turn", True):
                        turns[int(event["turn_index"])] = event["text"]
                elif event.get("type") == "session_done":
                    return " ".join(text for _, text in sorted(turns.items()) if text.strip())
                elif event.get("type") == "error":
                    raise RuntimeError("Fish ASR failed; outcome UNKNOWN, no automatic retry")
            raise RuntimeError("Fish ASR closed without session_done; outcome UNKNOWN")

        sender = asyncio.create_task(send())
        receiver = asyncio.create_task(receive())
        try:
            finished, _ = await asyncio.wait((sender, receiver), return_when=asyncio.FIRST_COMPLETED)
            if sender in finished:
                await sender
            return await receiver
        finally:
            for task in (sender, receiver):
                task.cancel()
            for task in (sender, receiver):
                with suppress(asyncio.CancelledError, Exception):
                    await task
