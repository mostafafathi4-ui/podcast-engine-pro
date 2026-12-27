"""Speechify cloud renderer, runnable as a plain stdlib-only file.

Models and voices are settings. No automatic retries of billable requests.
Speech uses Base64 JSON; stream uses little-endian PCM wrapped as real WAV.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import io
import json
import os
import re
import tempfile
import urllib.error
import urllib.request
import wave
import xml.etree.ElementTree as ET
from html import escape
from pathlib import Path

BASE = "https://api.speechify.ai/v1"
RATE = 24000


class SynthesisUnknown(RuntimeError):
    """The service might have billed the request. Do not retry blindly."""


class SynthesisRejected(RuntimeError):
    """The service rejected the request before producing audio."""


def option(name: str, default: str = "") -> str:
    return (os.environ.get(f"VOZONDA_SPEECHIFY_{name}") or
            os.environ.get(f"SPEECHIFY_{name}") or default).strip()


def boolean(name: str, default: str = "true") -> bool:
    value = option(name, default).lower()
    if value not in ("true", "false", "1", "0"):
        raise ValueError(f"SPEECHIFY_{name} must be true or false")
    return value in ("true", "1")


def delivery(text: str, config: dict) -> str:
    """Escape plain text. Explicit SSML is opt-in and must be well formed."""
    if config.get("ssml", False):
        if "<!" in text:
            raise ValueError("SSML declarations are not allowed")
        try:
            root = ET.fromstring(text)
        except ET.ParseError as exc:
            raise ValueError("invalid SSML") from exc
        if root.tag != "speak":
            raise ValueError("SSML must have a speak root")
        return text
    attributes = {}
    for name, low, high, suffix in (("rate", -50, 9900, "%"), ("pitch", -83, 100, "%"),
                                    ("volume", -60, 20, "dB")):
        value = str(config.get(name, option(name.upper()))).strip()
        if not value:
            continue
        choices = {"medium", "default"} | ({"x-slow", "slow", "fast", "x-fast"} if name == "rate"
                   else {"x-low", "low", "high", "x-high"} if name == "pitch"
                   else {"silent", "x-soft", "soft", "loud", "x-loud"})
        if value not in choices:
            if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?" + re.escape(suffix), value):
                raise ValueError(f"invalid prosody {name}")
            if not low <= float(value[:-len(suffix)]) <= high:
                raise ValueError(f"prosody {name} out of range")
        attributes[name] = value
    content = escape(text)
    if attributes:
        attrs = " ".join(f'{key}="{escape(value, quote=True)}"' for key, value in attributes.items())
        content = f"<prosody {attrs}>{content}</prosody>"
    return f"<speak>{content}</speak>"


def request_audio(payload: dict, mode: str, key: str) -> tuple[bytes, dict]:
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json",
               "Speechify-Caller": "vozonda"}
    if mode == "stream":
        headers["Accept"] = "audio/pcm"
    request = urllib.request.Request(
        f"{BASE}/audio/{mode}", data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers, method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = response.read()
        if mode == "speech":
            result = json.loads(raw)
            audio = base64.b64decode(result.pop("audio_data"), validate=True)
            return audio, {k: result[k] for k in ("speech_marks", "billable_characters_count", "output_format")
                           if k in result}
        return raw, {}
    except urllib.error.HTTPError as exc:
        if exc.code >= 500 or exc.code == 408:
            raise SynthesisUnknown(f"Speechify HTTP {exc.code}; outcome UNKNOWN, do not retry") from None
        raise SynthesisRejected(f"Speechify request rejected: HTTP {exc.code}") from None
    except (OSError, TimeoutError, ValueError, KeyError, TypeError, binascii.Error) as exc:
        raise SynthesisUnknown("Speechify outcome UNKNOWN; do not retry automatically") from exc


def finalized_wav(audio: bytes) -> bytes:
    """Finalize RIFF's streaming length sentinels returned by the speech API.

    A data size of 0xffffffff means unknown length, not four GB of samples.
    Ordinary finite sizes must still match the received data exactly.
    """
    data = bytearray(audio)
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("not a RIFF WAV")
    if data[4:8] == b"\xff" * 4:
        data[4:8] = (len(data) - 8).to_bytes(4, "little")
    at = 12
    while at + 8 <= len(data):
        size = int.from_bytes(data[at + 4:at + 8], "little")
        if data[at:at + 4] == b"data":
            if size == 0xffffffff:
                data[at + 4:at + 8] = (len(data) - at - 8).to_bytes(4, "little")
            break
        at += 8 + size + size % 2
    with wave.open(io.BytesIO(data), "rb") as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, RATE) or not wav.getnframes():
            raise ValueError("unexpected WAV format")
        expected = wav.getnframes() * 2
        if expected > len(data) or len(wav.readframes(wav.getnframes())) != expected:
            raise ValueError("truncated WAV")
    return bytes(data)


def render_segment(
    text: str, voice_id: str, out_path: Path, *, api_key: str = "", model: str = "",
    language: str = "", voice_config: dict | None = None,
) -> Path:
    config = dict(voice_config or {})
    mode = str(config.get("mode", option("MODE", "speech")))
    voice_id = voice_id or option("VOICE")
    model = model or option("MODEL")
    key = api_key or option("API_KEY")
    if mode not in ("speech", "stream"):
        raise ValueError("Speechify mode must be speech or stream")
    if not text.strip() or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", voice_id):
        raise ValueError("nonempty text and a valid Speechify voice ID are required")
    if not model or not key:
        raise ValueError("SPEECHIFY_MODEL and SPEECHIFY_API_KEY are required")
    out = Path(out_path)
    suffix = out.suffix.lower()
    formats = {".wav": "wav", ".mp3": "mp3", ".ogg": "ogg", ".aac": "aac"}
    if suffix not in formats:
        raise ValueError("output must be WAV, MP3, OGG or AAC")
    spoken = delivery(text.strip(), config)
    root = ET.fromstring(spoken)
    count = len("".join(root.itertext()))
    if count > (2000 if mode == "speech" else 20000) or len(spoken) > 20000:
        raise ValueError("Speechify input exceeds endpoint limit; split into shorter turns")
    payload: dict = {"input": spoken, "voice_id": voice_id, "model": model,
                     "options": {"loudness_normalization": config.get("loudness_normalization", boolean("LOUDNESS_NORMALIZATION")),
                                 "text_normalization": config.get("text_normalization", boolean("TEXT_NORMALIZATION"))}}
    language = language or option("LANGUAGE")
    language = {"persian": "fa-IR", "farsi": "fa-IR", "fa": "fa-IR", "english": "en-US"}.get(language.lower(), language)
    if language and language != "auto":
        payload["language"] = language
    if config.get("pronunciations"):
        payload["pronunciations"] = config["pronunciations"]
    pcm = mode == "stream" and suffix == ".wav"
    if pcm:
        payload["output_format"] = f"pcm_{RATE}"
    elif mode == "speech":
        payload["audio_format"] = formats[suffix]
        if suffix == ".wav":
            payload["output_format"] = f"wav_{RATE}"
    else:
        payload["output_format"] = {".mp3": "mp3_24000_128", ".ogg": "ogg_24000", ".aac": "aac_24000"}[suffix]
    audio, metadata = request_audio(payload, mode, key)
    if not audio or (pcm and len(audio) % 2):
        raise SynthesisUnknown("Speechify invalid/empty audio; outcome UNKNOWN, do not retry")
    if pcm:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            wav.writeframes(audio)
        audio = buf.getvalue()
    if suffix == ".wav":
        try:
            audio = finalized_wav(audio)
        except (wave.Error, EOFError, ValueError) as exc:
            raise SynthesisUnknown("Speechify invalid WAV; outcome UNKNOWN, do not retry") from exc
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(audio)
    out.with_suffix(".speechify.json").write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
    return out


def render_config(config: dict) -> None:
    out = Path(config["out"])
    if out.suffix.lower() != ".wav":
        raise ValueError("episode output must be WAV")
    voices = config.get("voices", {})
    timings: list[float] = []
    pieces: list[bytes] = []
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="speechify-", dir=out.parent) as folder:
        for index, segment in enumerate(config.get("segments", [])):
            text = segment.get("text", "").strip()
            if not text:
                timings.append(0.0)
                continue
            voice = voices.get(segment.get("speaker", "solo"), {})
            settings = dict(config.get("voice_config", {}))
            if isinstance(voice, dict):
                settings.update(voice.get("voice_config", {}))
                speed = voice.get("speed", config.get("speed"))
                if speed is not None:
                    settings["rate"] = f"{(float(speed) - 1) * 100:+g}%"
            voice_id = voice if isinstance(voice, str) else voice.get("timbre", "")
            gap = int(segment.get("gap_ms", config.get("gap_ms", 200)))
            if not 0 <= gap <= 10000:
                raise ValueError("gap_ms must be between 0 and 10000")
            target = Path(folder) / f"{index}.wav"
            render_segment(text, voice_id, target, model=config.get("model", ""),
                           language=config.get("language", ""), voice_config=settings)
            with wave.open(str(target), "rb") as wav:
                frames = wav.readframes(wav.getnframes())
            frames += b"\0\0" * int(RATE * gap / 1000)
            pieces.append(frames)
            timings.append(len(frames) / (RATE * 2))
    if not pieces:
        raise ValueError("no nonempty segments")
    with wave.open(str(out), "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        wav.writeframes(b"".join(pieces))
    out.with_suffix(".timing.json").write_text(json.dumps(timings), encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps({
        "engine": "speechify", "turns": timings, "sample_rate": RATE, "duration_s": sum(timings),
    }), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    try:
        render_config(json.loads(Path(args.config).read_text(encoding="utf-8")))
    except (RuntimeError, ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
