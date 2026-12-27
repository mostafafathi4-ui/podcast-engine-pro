"""CAMB cloud TTS, plain-file stdlib renderer with durable no-retry receipts.

Model names, approved models and their documented capabilities are configuration,
not routing constants. The API process loads .env.local through envfile before
launching this renderer; standalone callers must provide the same environment.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import re
import tempfile
import urllib.error
import urllib.request
import wave
from pathlib import Path

BASE = "https://client.camb.ai/apis"
OPENAPI = "https://docs.camb.ai/api-reference/endpoint/openapi.json"


class SynthesisUnknown(RuntimeError):
    """The request may have been billed. Never automatically retry."""


class SynthesisRejected(RuntimeError):
    """The service explicitly rejected the request."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_request(request: urllib.request.Request, timeout: int = 90):
    """Never forward a server-side credential to an HTTP redirect target."""
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=timeout)


def option(name: str, default: str = "") -> str:
    return (os.environ.get(f"VOZONDA_CAMB_{name}") or os.environ.get(f"CAMB_{name}") or default).strip()


def configured_voice(language: str = "") -> str:
    language = language or option("LANGUAGE")
    code = {"persian": "fa", "farsi": "fa", "english": "en"}.get(language.lower(), language.lower()).split("-")[0]
    return (option("VOICE_" + code.upper()) if code else "") or option("VOICE")


def settings() -> dict:
    config = json.loads(option("VOICE_CONFIG") or option("OPTIONS", "{}"))
    if not isinstance(config, dict):
        raise TypeError("CAMB_VOICE_CONFIG/CAMB_OPTIONS must be a JSON object")
    return config


def capabilities(config: dict, model: str) -> dict:
    profiles = config.get("model_capabilities")
    if profiles is None:
        source = option("CAPABILITIES_FILE")
        profiles = json.loads(Path(source).read_text(encoding="utf-8") if source else option("CAPABILITIES", "{}"))
    if not isinstance(profiles, dict) or not isinstance(profiles.get(model), dict):
        raise TypeError("configure CAMB_CAPABILITIES or CAMB_CAPABILITIES_FILE from current official docs")
    allowed = config.get("allowed_models", [item.strip() for item in option("ALLOWED_MODELS").split(",") if item.strip()])
    if not isinstance(allowed, list) or not model or model not in allowed:
        raise ValueError("CAMB model must be explicitly approved in CAMB_ALLOWED_MODELS")
    return profiles[model]


def numeric(value: object, low: float, high: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high} (local safety bounds)")
    return float(value)


def payload(text: str, voice: str, model: str, fmt: str, config: dict, language: str) -> dict:
    profile = capabilities(config, model)
    if not isinstance(text, str) or not 3 <= len(text.strip()) <= 3000:
        raise ValueError("CAMB text must be 3 to 3000 characters; split long podcast turns")
    if not isinstance(voice, str) or not re.fullmatch(r"[1-9][0-9]{0,14}", voice):
        raise ValueError("CAMB voice must be a positive integer ID from its own list-voices catalog")
    language = {"fa": "fa-ir", "persian": "fa-ir", "farsi": "fa-ir", "en": "en-us", "english": "en-us"}.get(
        language.lower(), language.lower())
    if language not in profile.get("languages", []):
        raise ValueError("language is not documented for this configured CAMB model")
    if fmt not in profile.get("formats", []):
        raise ValueError("output format is not documented for this configured CAMB model")
    internal = {"model_capabilities", "allowed_models", "format", "sample_rate", "speed", "speaking_rate"}
    booleans = {"enhance_reference_audio_quality", "maintain_source_accent", "apply_enhancement",
                "enhance_named_entities_pronunciation"}
    unknown = set(config) - internal - booleans - {"user_instructions", "inference_options"}
    if unknown:
        raise ValueError("unsupported CAMB controls: " + ", ".join(sorted(unknown)))
    output: dict = {"format": fmt}
    if "sample_rate" in config:
        rate = config["sample_rate"]
        if isinstance(rate, bool) or not isinstance(rate, int) or not 8000 <= rate <= 192000:
            raise ValueError("sample_rate must be an integer within local safety bounds 8000..192000")
        output["sample_rate"] = rate
    body: dict = {"text": text.strip(), "voice_id": int(voice), "speech_model": model,
                  "language": language, "output_configuration": output}
    voice_settings: dict = {}
    for name in booleans | {"user_instructions"}:
        if name not in config:
            continue
        if name not in profile.get("controls", []):
            raise ValueError(f"{name} is not documented for this configured CAMB model")
        value = config[name]
        if name in booleans and not isinstance(value, bool):
            raise ValueError(f"{name} must be boolean")
        if name == "user_instructions" and (not isinstance(value, str) or not 1 <= len(value.strip()) <= 1000):
            raise ValueError("user_instructions must be 1..1000 characters (local safety bound)")
        if name == "apply_enhancement":
            output[name] = value
        elif name in ("enhance_reference_audio_quality", "maintain_source_accent"):
            voice_settings[name] = value
        else:
            body[name] = value
    if "speed" in config or "speaking_rate" in config:
        if "speaking_rate" not in profile.get("controls", []):
            raise ValueError("speaking_rate is not documented for this configured CAMB model")
        voice_settings["speaking_rate"] = numeric(config.get("speaking_rate", config.get("speed")), .5, 2, "speaking_rate")
    if voice_settings:
        body["voice_settings"] = voice_settings
    if "inference_options" in config:
        inference = config["inference_options"]
        if not isinstance(inference, dict):
            raise TypeError("inference_options must be an object")
        validated = {}
        ranges = {"stability": (0, 1), "temperature": (.01, 4), "inference_steps": (1, 1000),
                  "speaker_similarity": (0, 1)}
        for name, value in inference.items():
            if name not in ranges and name != "acoustic_quality_boost":
                raise ValueError("unsupported inference option")
            if name not in profile.get("controls", []):
                raise ValueError(f"{name} is not documented for this configured CAMB model")
            if name == "acoustic_quality_boost":
                if not isinstance(value, bool):
                    raise TypeError("acoustic_quality_boost must be boolean")
            else:
                numeric(value, *ranges[name], name)
                if name == "inference_steps" and (isinstance(value, bool) or not isinstance(value, int)):
                    raise TypeError("inference_steps must be an integer")
            validated[name] = value
        body["inference_options"] = validated
    return body


def finalized_wav(audio: bytes, rate: int | None = None) -> tuple[bytes, float]:
    """Fix only streaming RIFF length sentinels; reject truncated finite WAVs."""
    data = bytearray(audio)
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("not a WAV container")
    if data[4:8] == b"\xff" * 4:
        data[4:8] = (len(data) - 8).to_bytes(4, "little")
    elif int.from_bytes(data[4:8], "little") != len(data) - 8:
        raise ValueError("incomplete WAV container")
    at = 12
    while at + 8 <= len(data):
        size = int.from_bytes(data[at + 4:at + 8], "little")
        if data[at:at + 4] == b"data" and size == 0xffffffff:
            data[at + 4:at + 8] = (len(data) - at - 8).to_bytes(4, "little")
            break
        at += 8 + size + size % 2
    with wave.open(io.BytesIO(data), "rb") as wav:
        expected = wav.getnframes() * wav.getnchannels() * wav.getsampwidth()
        if (wav.getnchannels(), wav.getsampwidth()) != (1, 2) or not wav.getnframes():
            raise ValueError("podcast WAV must be nonempty mono PCM16")
        if (rate is not None and wav.getframerate() != rate) or len(wav.readframes(wav.getnframes())) != expected:
            raise ValueError("unexpected sample rate or truncated WAV")
        duration = wav.getnframes() / wav.getframerate()
    return bytes(data), duration


def atomic_json(path: Path, value: dict) -> None:
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def render_segment(text: str, voice_id: str, out_path: Path, *, api_key: str = "", model: str = "",
                   language: str = "", voice_config: dict | None = None) -> Path:
    config = {**settings(), **(voice_config or {})}
    model = model or option("MODEL")
    key = api_key or option("API_KEY")
    if not key:
        raise ValueError("CAMB_API_KEY is required server-side")
    out = Path(out_path)
    fmt = config.get("format") or {".wav": "wav", ".mp3": "mp3", ".flac": "flac", ".aac": "adts"}.get(out.suffix.lower())
    if not fmt or (out.suffix.lower() == ".pcm" and "format" not in config):
        raise ValueError("CAMB output must be WAV, MP3, FLAC, AAC or explicit raw PCM")
    expected_suffix = {"wav": ".wav", "mp3": ".mp3", "flac": ".flac", "adts": ".aac"}.get(fmt, ".pcm")
    if out.suffix.lower() != expected_suffix:
        raise ValueError("CAMB output extension must match the requested container")
    body = payload(text, voice_id or configured_voice(language), model, fmt, config, language or option("LANGUAGE"))
    receipt = out.with_suffix(out.suffix + ".request.json")
    if out.exists() or receipt.exists():
        raise ValueError("CAMB output or request receipt already exists; never regenerate or retry blindly")
    out.parent.mkdir(parents=True, exist_ok=True)
    record: dict = {"provider": "camb", "endpoint": BASE + "/tts-stream", "request": body,
                    "outcome": "PREPARED", "automatic_retries": 0}
    # Exclusive creation and fsync precede the only billable network attempt.
    with receipt.open("x", encoding="utf-8") as handle:
        json.dump(record, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    record["outcome"] = "UNKNOWN"
    atomic_json(receipt, record)
    request = urllib.request.Request(BASE + "/tts-stream", data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                     method="POST", headers={"x-api-key": key, "Content-Type": "application/json"})
    try:
        with open_request(request) as response:
            if hasattr(response, "headers") and "json" in response.headers.get("Content-Type", "").lower():
                raise ValueError("expected audio, received JSON")
            credits = response.headers.get("X-Credits-Required") if hasattr(response, "headers") else None
            if credits is not None and re.fullmatch(r"\d+(?:\.\d+)?", credits):
                record["credits_required"] = credits
            audio = response.read(64 * 1024 * 1024 + 1)
        if not audio or len(audio) > 64 * 1024 * 1024:
            raise ValueError("empty or oversized audio response")
        if fmt == "wav":
            audio, record["duration_s"] = finalized_wav(audio, config.get("sample_rate"))
        elif fmt == "flac" and not audio.startswith(b"fLaC"):
            raise ValueError("invalid FLAC response")
        elif fmt == "mp3" and not (audio.startswith(b"ID3") or (len(audio) > 1 and audio[0] == 255 and audio[1] & 224 == 224)):
            raise ValueError("invalid MP3 response")
        elif fmt == "adts" and not (len(audio) > 1 and audio[0] == 255 and audio[1] & 246 == 240):
            raise ValueError("invalid ADTS response")
        elif fmt.startswith("pcm_") and len(audio) % (2 if "16" in fmt else 4):
            raise ValueError("incomplete PCM sample")
        record["sha256"] = hashlib.sha256(audio).hexdigest()
        record["bytes"] = len(audio)
        with tempfile.NamedTemporaryFile(dir=out.parent, suffix=out.suffix, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(audio)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            temporary.replace(out)
        finally:
            temporary.unlink(missing_ok=True)
        record["outcome"] = "SUCCEEDED"
        atomic_json(receipt, record)
    except urllib.error.HTTPError as exc:
        record["http_status"] = exc.code
        rejected = 400 <= exc.code < 500 and exc.code != 408
        record["outcome"] = "REJECTED" if rejected else "UNKNOWN"
        try:
            atomic_json(receipt, record)
        except OSError:
            raise SynthesisUnknown("CAMB could not persist its rejection receipt; outcome UNKNOWN; do not retry") from None
        kind = SynthesisRejected if rejected else SynthesisUnknown
        raise kind(f"CAMB HTTP {exc.code}; outcome {record['outcome']}; no automatic retry") from None
    except Exception:
        record["outcome"] = "UNKNOWN"
        try:
            atomic_json(receipt, record)
        except OSError:
            pass  # The fsynced UNKNOWN receipt already protects uncertain outcomes.
        raise SynthesisUnknown("CAMB outcome UNKNOWN; no automatic retry; inspect the request receipt") from None
    return out


def render_config(cfg: dict) -> None:
    out = Path(cfg["out"])
    if out.suffix.lower() != ".wav" or out.exists():
        raise ValueError("CAMB episode needs a new WAV output path")
    if cfg.get("native_dialogue"):
        raise ValueError("CAMB tts-stream accepts one voice per request; use per-turn podcast assembly")
    global_config = {**settings(), **(cfg.get("voice_config") or {})}
    model = cfg.get("model") or option("MODEL")
    rate = global_config.get("sample_rate", 48000)
    prepared: list[tuple[str, str, str, dict, float] | None] = []
    segments = cfg.get("segments", [])
    for segment in segments:
        text = str(segment.get("text", "")).strip()
        if not text:
            prepared.append(None)
            continue
        speaker = str(segment.get("speaker") or "solo")
        voice = (cfg.get("voices") or {}).get(speaker) or configured_voice(cfg.get("language", ""))
        config = {**global_config, **(cfg.get("voice_configs") or {}).get(speaker, {}), "sample_rate": rate}
        if isinstance(voice, dict):
            config.update(voice.get("voice_config") or {})
            speed = voice.get("speed", cfg.get("speed"))
            if speed is not None:
                config["speed"] = speed
            voice = voice.get("timbre") or configured_voice(cfg.get("language", ""))
        elif cfg.get("speed") is not None:
            config["speed"] = cfg["speed"]
        config["sample_rate"] = rate
        gap = numeric(segment.get("gap_ms", cfg.get("gap_ms", 220)), 0, 10000, "gap_ms")
        payload(text, str(voice), model, "wav", config, cfg.get("language") or option("LANGUAGE"))
        prepared.append((text, speaker, str(voice), config, gap))
    if not any(prepared):
        raise ValueError("no nonempty CAMB segments")
    folder = out.with_suffix(".camb-parts")
    # Persistent receipts survive later-turn failure and prevent duplicate billing.
    folder.mkdir(parents=True, exist_ok=False)
    frames: list[bytes] = []
    timings = []
    timeline = []
    cursor = 0.0
    for index, item in enumerate(prepared):
        if item is None:
            timings.append(0.0)
            continue
        text, speaker, voice, config, gap = item
        part = render_segment(text, voice, folder / f"{index:05}.wav", model=model,
                              language=cfg.get("language", ""), voice_config=config)
        with wave.open(str(part), "rb") as wav:
            audio = wav.readframes(wav.getnframes())
        duration = len(audio) / (rate * 2)
        timeline.append({"speaker": speaker, "text": text, "start": cursor, "end": cursor + duration})
        silence = b"\0\0" * int(rate * gap / 1000) if any(prepared[index + 1:]) else b""
        frames.extend((audio, silence))
        elapsed = duration + len(silence) / (rate * 2)
        timings.append(elapsed)
        cursor += elapsed
    temporary = folder / "joined.wav"
    with wave.open(str(temporary), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(b"".join(frames))
    temporary.replace(out)
    out.with_suffix(".timing.json").write_text(json.dumps(timings), encoding="utf-8")
    atomic_json(out.with_suffix(".json"), {"engine": "camb", "model": model, "turns": timings,
                "timeline": timeline, "sample_rate": rate, "duration_s": cursor})


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    try:
        render_config(json.loads(args.config.read_text(encoding="utf-8")))
    except (ValueError, RuntimeError, OSError, TypeError):
        parser.exit(1, "CAMB render failed; inspect persistent request receipts; do not retry uncertain outcomes\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
