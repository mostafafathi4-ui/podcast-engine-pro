"""Stdlib-only TTS.ai renderer. One submission, bounded polling, no billable retries.

Models and their capability allowlists are configuration, not baked-in defaults.
Only the documented queued TTS endpoint is implemented; no account mutations.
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
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
from pathlib import Path

BASE = "https://api.tts.ai/v1"
MAX_AUDIO_BYTES = 64 * 1024 * 1024


class SynthesisUnknown(RuntimeError):
    """Generation may have consumed credits. Never re-submit automatically."""

    def __init__(self, message: str, *, category: str = "undiagnosed", stage: str = "unknown",
                 http_status: int | None = None):
        super().__init__(message)
        # Only caller-independent categories and numeric status. No body, URL,
        # headers, transport exception text, job UUID or credentials.
        self.diagnostic = {"category": category, "stage": stage, "http_status": http_status}


def unknown_transport(exc: Exception, stage: str) -> SynthesisUnknown:
    status = None
    if isinstance(exc, urllib.error.HTTPError):
        category, status = "http_error", exc.code
    elif isinstance(exc, TimeoutError) or (isinstance(exc, urllib.error.URLError)
                                          and isinstance(exc.reason, TimeoutError)):
        category = "timeout"
    elif isinstance(exc, OSError):
        category = "transport_error"
    else:
        category = "invalid_body"
    status_text = f" HTTP {status}" if status is not None else ""
    return SynthesisUnknown(
        f"TTS.ai {stage} {category}{status_text}; outcome UNKNOWN, do not re-submit",
        category=category, stage=stage, http_status=status,
    )


class SynthesisRejected(RuntimeError):
    """The submission was explicitly rejected before generation."""


def option(name: str, default: str = "") -> str:
    return (os.environ.get("VOZONDA_TTS_AI_" + name) or
            os.environ.get("TTS_AI_" + name) or default).strip()


def settings() -> dict:
    value = json.loads(option("VOICE_CONFIG", option("OPTIONS", "{}")))
    if not isinstance(value, dict):
        raise TypeError("TTS_AI_VOICE_CONFIG / TTS_AI_OPTIONS must be a JSON object")
    return value


def number(value: object, low: float, high: float, name: str) -> float:
    if (isinstance(value, bool) or not isinstance(value, (float, int)) or
            not math.isfinite(value) or not low <= value <= high):
        raise ValueError(f"{name} must be between {low} and {high}")
    return float(value)


def payload(text: str, voice: str, model: str, fmt: str, config: dict, language: str = "") -> dict:
    allowed = config.get("allowed_models", option("ALLOWED_MODELS").split(","))
    if not isinstance(allowed, list) or any(not isinstance(item, str) for item in allowed):
        raise ValueError("allowed_models must be a list of model IDs")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", model) or model not in allowed:
        raise ValueError("model must be in TTS_AI_ALLOWED_MODELS, verified against the official catalog")
    if (not isinstance(voice, str) or not 1 <= len(voice) <= 200 or
            any(ord(c) < 32 for c in voice) or voice.startswith(("uv_", "marketplace:"))):
        raise ValueError("a preset TTS.ai voice ID is required; saved/marketplace voices are not supported")
    limit = number(config.get("max_chars", 500), 1, 5000, "max_chars")
    if not isinstance(text, str) or not text.strip() or len(text) > limit:
        raise ValueError("nonempty text within max_chars is required; split long podcast turns")
    if fmt not in ("wav", "mp3", "ogg", "flac"):
        raise ValueError("TTS.ai output must be WAV, MP3, OGG or FLAC")
    known = {"speed", "instructions", "pronunciations", "allowed_models", "instruction_models",
             "max_chars", "poll_timeout", "mode"}
    if set(config) - known:
        raise ValueError("unsupported TTS.ai control")
    if config.get("mode", "queued") != "queued":
        raise ValueError("only queued TTS.ai mode is implemented; streaming is not silently substituted")
    number(config.get("poll_timeout", 120), 1, 300, "poll_timeout")
    body = {"model": model, "voice": voice, "text": text, "format": fmt,
            "speed": number(config.get("speed", 1.0), .5, 2, "speed"), "stream": False}
    language = {"persian": "fa", "farsi": "fa", "fa-ir": "fa", "english": "en"}.get(language.lower(), language)
    if language and language != "auto":
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,34}", language):
            raise ValueError("invalid language code")
        body["language"] = language
    instructions = config.get("instructions", "")
    if not isinstance(instructions, str) or len(instructions) > 500:
        raise ValueError("instructions must be at most 500 characters")
    if instructions:
        instruction_models = config.get("instruction_models", option("INSTRUCTION_MODELS").split(","))
        if not isinstance(instruction_models, list) or model not in instruction_models:
            raise ValueError("instructions require a model in TTS_AI_INSTRUCTION_MODELS")
        body["instructions"] = instructions
    if "pronunciations" in config:
        rules = config["pronunciations"]
        if isinstance(rules, dict):
            valid = all(isinstance(k, str) and k and isinstance(v, str) and v for k, v in rules.items())
        elif isinstance(rules, list):
            valid = all(isinstance(r, dict) and set(r) <= {"word", "replacement", "language", "case_sensitive"}
                        and isinstance(r.get("word"), str) and r["word"]
                        and isinstance(r.get("replacement"), str) and r["replacement"]
                        and ("case_sensitive" not in r or isinstance(r["case_sensitive"], bool))
                        and ("language" not in r or isinstance(r["language"], str)) for r in rules)
        else:
            valid = False
        if not valid or len(rules) > 200 or len(json.dumps(rules)) > 20000:
            raise ValueError("invalid per-request pronunciations")
        body["pronunciations"] = rules
    return body


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Do not leak Bearer credentials or follow audio redirects to arbitrary hosts."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_request(request: urllib.request.Request, timeout: float = 30):
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=timeout)


def read_response(request: urllib.request.Request, limit: int = MAX_AUDIO_BYTES, timeout: float = 30) -> bytes:
    with open_request(request, timeout=timeout) as response:
        raw = response.read(limit + 1)
    if not raw or len(raw) > limit:
        raise ValueError("empty or oversized TTS.ai response")
    return raw


def json_object(raw: bytes, *, allow_failed: bool = False) -> dict:
    result = json.loads(raw)
    if not isinstance(result, dict) or (result.get("error") and not (allow_failed and result.get("status") == "failed")):
        raise ValueError("TTS.ai returned an error or invalid JSON object")
    return result


def catalog(kind: str) -> dict:
    if kind not in ("models", "voices"):
        raise ValueError("catalog must be models or voices")
    headers = {"Accept": "application/json"}
    if option("API_KEY"):
        headers["Authorization"] = "Bearer " + option("API_KEY")
    try:
        return json_object(read_response(urllib.request.Request(f"{BASE}/{kind}/", headers=headers), 2 * 1024 * 1024))
    except (OSError, ValueError):
        raise RuntimeError("TTS.ai catalog unavailable; no synthesis attempted") from None


def audio_url(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError("missing result URL")
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname not in ("api.tts.ai", "tts.ai") or
            parsed.port not in (None, 443) or parsed.username or parsed.password or parsed.fragment or
            not parsed.path.startswith(("/static/downloads/", "/media/", "/v1/results/"))):
        raise ValueError("result URL is not an approved official TTS.ai download")
    return value


def request_audio(body: dict, key: str, poll_timeout: float) -> tuple[bytes, dict]:
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    request = urllib.request.Request(BASE + "/tts/", headers=headers,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"), method="POST")
    try:
        raw = read_response(request)
    except urllib.error.HTTPError as exc:
        if 400 <= exc.code < 500 and exc.code != 408:
            raise SynthesisRejected(f"TTS.ai submission rejected: HTTP {exc.code}") from None
        raise unknown_transport(exc, "submit") from None
    except (OSError, ValueError) as exc:
        raise unknown_transport(exc, "submit") from None
    stage = "submit_response"
    try:
        # Some official examples describe a direct binary response instead of a job.
        if not raw.lstrip().startswith((b"{", b"[")):
            return raw, {"transport": "direct"}
        result = json_object(raw)
        job = result.get("uuid")
        if not isinstance(job, str) or not re.fullmatch(r"[A-Za-z0-9-]{16,64}", job):
            raise SynthesisUnknown("TTS.ai missing/invalid UUID; outcome UNKNOWN, do not re-submit",
                                   category="missing_uuid", stage=stage)
        metadata = {"transport": "queued", "uuid": job}
        for name in ("credits_used", "credits_remaining"):
            if isinstance(result.get(name), (int, float)):
                metadata[name] = result[name]
        deadline = time.monotonic() + poll_timeout
        while time.monotonic() < deadline:
            stage = "poll"
            request = urllib.request.Request(BASE + "/speech/results/?" + urllib.parse.urlencode({"uuid": job}),
                                             headers={"Authorization": "Bearer " + key})
            result = json_object(read_response(request, 1024 * 1024, min(30, max(1, deadline - time.monotonic()))),
                                 allow_failed=True)
            status = result.get("status")
            if status == "completed":
                try:
                    url = audio_url(result.get("result_url") or result.get("cdn_url") or result.get("url"))
                except (ValueError, TypeError):
                    raise SynthesisUnknown("TTS.ai result URL rejected; outcome UNKNOWN, do not re-submit",
                                           category="unsafe_result_url", stage=stage) from None
                # Result URLs may be signed. Never persist/log them or attach credentials.
                stage = "download"
                return read_response(urllib.request.Request(url)), metadata
            if status not in ("queued", "pending", "processing"):
                category = "job_failed" if status == "failed" else "unknown_job_status"
                raise SynthesisUnknown("TTS.ai job not completed; outcome UNKNOWN, do not re-submit",
                                       category=category, stage=stage)
            time.sleep(min(1.5, max(0, deadline - time.monotonic())))
        raise SynthesisUnknown("TTS.ai polling deadline exceeded; outcome UNKNOWN, do not re-submit",
                               category="poll_deadline", stage="poll")
    except (OSError, ValueError, TypeError) as exc:
        raise unknown_transport(exc, stage) from None


def validate_audio(audio: bytes, fmt: str) -> dict:
    if fmt == "wav":
        if audio[:4] != b"RIFF" or audio[8:12] != b"WAVE" or int.from_bytes(audio[4:8], "little") + 8 != len(audio):
            raise ValueError("invalid WAV container")
        with wave.open(io.BytesIO(audio), "rb") as wav:
            channels, width, rate, frames = wav.getparams()[:4]
            if (channels not in (1, 2) or width != 2 or not 8000 <= rate <= 96000 or not frames or
                    len(wav.readframes(frames)) != frames * channels * width):
                raise ValueError("invalid or truncated PCM16 WAV")
            return {"duration_s": frames / rate, "sample_rate": rate, "channels": channels, "frames": frames}
    signatures = {"mp3": audio.startswith(b"ID3") or (len(audio) > 2 and audio[0] == 255 and audio[1] & 224 == 224),
                  "ogg": audio.startswith(b"OggS"), "flac": audio.startswith(b"fLaC")}
    if not signatures.get(fmt):
        raise ValueError("invalid compressed audio signature")
    return {"duration_s": None, "validation": "container signature only; ffprobe required for duration"}


def render_segment(text: str, voice_id: str, out_path: Path, *, api_key: str = "", model: str = "",
                   language: str = "", voice_config: dict | None = None) -> Path:
    config = {**settings(), **(voice_config or {})}
    out = Path(out_path)
    fmt = out.suffix.lower().lstrip(".")
    body = payload(text, voice_id or option("VOICE"), model or option("MODEL"), fmt, config,
                   language or option("LANGUAGE"))
    key = api_key or option("API_KEY")
    if not key:
        raise ValueError("TTS_AI_API_KEY is required")
    audio, metadata = request_audio(body, key, float(config.get("poll_timeout", 120)))
    try:
        metadata.update(validate_audio(audio, fmt))
    except (ValueError, wave.Error, EOFError):
        raise SynthesisUnknown("TTS.ai invalid audio; outcome UNKNOWN, do not re-submit",
                               category="invalid_audio", stage="validate_audio") from None
    temporary = None
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=out.parent, suffix=out.suffix, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(audio)
        temporary.replace(out)
        out.with_suffix(out.suffix + ".metadata.json").write_text(json.dumps({
            "provider": "tts_ai", "outcome": "SUCCEEDED", "request": body,
            "sha256": hashlib.sha256(audio).hexdigest(), **metadata,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        raise SynthesisUnknown("TTS.ai audio received but save incomplete; do not re-submit",
                               category="save_error", stage="save") from None
    finally:
        if temporary and temporary.exists():
            temporary.unlink(missing_ok=True)
    return out


def render_config(cfg: dict) -> None:
    out = Path(cfg["out"])
    if out.suffix.lower() != ".wav":
        raise ValueError("podcast output must be WAV")
    prepared = []
    for segment in cfg.get("segments", []):
        text = segment.get("text", "").strip()
        if not text:
            continue
        speaker = str(segment.get("speaker") or "solo")
        voice = cfg.get("voices", {}).get(speaker, option("VOICE"))
        config = {**settings(), **cfg.get("voice_config", {}), **cfg.get("voice_configs", {}).get(speaker, {})}
        if isinstance(voice, dict):
            config.update(voice.get("voice_config", {}))
            config["speed"] = voice.get("speed", cfg.get("speed", config.get("speed", 1)))
            voice = voice.get("timbre", option("VOICE"))
        elif "speed" in cfg:
            config["speed"] = cfg["speed"]
        model = cfg.get("model") or option("MODEL")
        language = cfg.get("language", "") or option("LANGUAGE")
        gap = number(segment.get("gap_ms", cfg.get("gap_ms", 220)), 0, 10000, "gap_ms")
        payload(text, voice, model, "wav", config, language)
        prepared.append((text, voice, model, language, config, gap, speaker))
    if not prepared:
        raise ValueError("no nonempty segments")
    out.parent.mkdir(parents=True, exist_ok=True)
    frames_list: list[bytes] = []
    durations: list[float] = []
    timeline = []
    audio_params = None
    cursor = 0.0
    with tempfile.TemporaryDirectory(prefix="tts-ai-", dir=out.parent) as folder:
        for index, (text, voice, model, language, config, gap, speaker) in enumerate(prepared):
            part = render_segment(text, voice, Path(folder) / f"{index}.wav", model=model,
                                  language=language, voice_config=config)
            with wave.open(str(part), "rb") as wav:
                params = (wav.getnchannels(), wav.getsampwidth(), wav.getframerate())
                frames = wav.readframes(wav.getnframes())
            if audio_params is not None and audio_params != params:
                raise SynthesisUnknown("TTS.ai turns have differing WAV formats; do not regenerate automatically")
            audio_params = params
            channels, width, rate = params
            duration = len(frames) / (channels * width * rate)
            timeline.append({"speaker": speaker, "start": cursor, "end": cursor + duration, "text": text})
            gap_frames = int(rate * gap / 1000) if index < len(prepared) - 1 else 0
            frames_list.append(frames + b"\0" * gap_frames * channels * width)
            durations.append(duration + gap_frames / rate)
            cursor += durations[-1]
        target = Path(folder) / "joined.wav"
        assert audio_params is not None
        with wave.open(str(target), "wb") as wav:
            wav.setparams((*audio_params, 0, "NONE", "not compressed"))
            wav.writeframes(b"".join(frames_list))
        target.replace(out)
    out.with_suffix(".timing.json").write_text(json.dumps(durations), encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps({"engine": "tts_ai", "turns": durations,
        "timeline": timeline, "duration_s": cursor, "sample_rate": audio_params[2]}, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    args = parser.parse_args()
    # This import is stdlib-only and works when executed as a plain file under -S.
    from sys import path

    path.insert(0, str(Path(__file__).resolve().parent.parent))
    from vozonda_api.envfile import load_env_file

    load_env_file()
    try:
        render_config(json.loads(args.config.read_text(encoding="utf-8")))
    except (RuntimeError, ValueError, TypeError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
