"""Fish cloud TTS. Plain-file stdlib renderer, no automatic billable retries."""
from __future__ import annotations

import argparse
import base64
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

BASE = "https://api.fish.audio"


class SynthesisUnknown(RuntimeError):
    """The request might have been billed. Never retry automatically."""


class SynthesisRejected(RuntimeError):
    """The service rejected this request."""


def option(name: str, default: str = "") -> str:
    return (os.environ.get(f"VOZONDA_FISH_{name}") or os.environ.get(f"FISH_{name}") or default).strip()


def settings() -> dict:
    value = json.loads(option("OPTIONS", "{}"))
    if not isinstance(value, dict):
        raise TypeError("FISH_OPTIONS must be a JSON object")
    return {"latency": option("LATENCY", "normal"), "speed": float(option("SPEED", "1")), **value}


def number(value: object, low: float, high: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return float(value)


def payload(text: str, voice: str | list[str], output_format: str, config: dict, language: str) -> dict:
    if not text.strip():
        raise ValueError("nonempty Fish text is required")
    voices = [voice] if isinstance(voice, str) else voice
    if not voices or any(not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", v) for v in voices):
        raise ValueError("valid Fish reference IDs are required")
    if isinstance(voice, list):
        indices = [int(i) for i in re.findall(r"<\|speaker:(\d+)\|>", text)]
        if not indices or max(indices) >= len(voice):
            raise ValueError("dialogue requires valid speaker tags matching reference_id")
    rate = config.get("sample_rate", 48000 if output_format == "opus" else 44100)
    rates = {"wav": (8000, 16000, 24000, 32000, 44100), "pcm": (8000, 16000, 24000, 32000, 44100),
             "mp3": (32000, 44100), "opus": (48000,)}
    if output_format not in rates or rate not in rates[output_format] or isinstance(rate, bool):
        raise ValueError("invalid Fish format/sample-rate combination")
    latency = config.get("latency", "normal")
    if latency not in ("normal", "balanced", "low"):
        raise ValueError("Fish latency must be normal, balanced or low")
    body = {"text": text, "reference_id": voice, "format": output_format, "sample_rate": rate,
            "latency": latency, "prosody": {"speed": number(config.get("speed", 1), .5, 2, "speed"),
            "volume": number(config.get("volume", 0), -60, 20, "volume")}}
    for name in ("normalize", "condition_on_previous_chunks"):
        if name in config:
            if not isinstance(config[name], bool):
                raise ValueError(f"{name} must be boolean")
            body[name] = config[name]
    if "normalize_loudness" in config:
        if not isinstance(config["normalize_loudness"], bool):
            raise ValueError("normalize_loudness must be boolean")
        body["prosody"]["normalize_loudness"] = config["normalize_loudness"]
    for name, low, high in (("temperature", 0, 1), ("top_p", 0, 1), ("repetition_penalty", 1, 3),
                            ("early_stop_threshold", 0, 1), ("chunk_length", 100, 300),
                            ("min_chunk_length", 0, 100), ("max_new_tokens", 1, 4096)):
        if name in config:
            value = number(config[name], low, high, name)
            if name in ("chunk_length", "min_chunk_length", "max_new_tokens") and not value.is_integer():
                raise ValueError(f"{name} must be an integer")
            body[name] = config[name]
    for name, choices in (("mp3_bitrate", (64, 128, 192)), ("opus_bitrate", (-1000, 24000, 32000, 48000, 64000))):
        if name in config:
            if config[name] not in choices or isinstance(config[name], bool):
                raise ValueError(f"invalid {name}")
            body[name] = config[name]
    # Some plans reject the mere presence of default prosody controls.
    for field, default in (("speed", 1), ("volume", 0)):
        if body["prosody"][field] == default:
            del body["prosody"][field]
    if not body["prosody"]:
        del body["prosody"]
    if language and language != "auto":
        language = {"persian": "fa", "english": "en", "farsi": "fa"}.get(language.lower(), language)
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,35}", language):
            raise ValueError("invalid language tag")
        body["language"] = language
    if "features" in config:
        if not isinstance(config["features"], list) or any(not isinstance(x, str) for x in config["features"]):
            raise ValueError("features must be a list of strings")
        body["features"] = config["features"]
    if "pronunciation_dictionary" in config:
        dictionaries = config["pronunciation_dictionary"]
        if not isinstance(dictionaries, list) or len(dictionaries) > 3:
            raise ValueError("at most three pronunciation dictionaries are supported")
        kinds = set()
        for dictionary in dictionaries:
            if not isinstance(dictionary, dict):
                raise TypeError("invalid pronunciation dictionary")
            if set(dictionary) == {"id", "version"}:
                kinds.add("ref")
                if any(not isinstance(v, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", v) for v in dictionary.values()):
                    raise ValueError("invalid dictionary reference")
            elif set(dictionary) == {"items"} and isinstance(dictionary["items"], list):
                kinds.add("inline")
                if len(dictionary["items"]) > 5000:
                    raise ValueError("too many pronunciation rules")
                for item in dictionary["items"]:
                    if (not isinstance(item, dict) or set(item) - {"key", "value", "type", "case_sensitive"}
                            or not isinstance(item.get("key"), str) or not 1 <= len(item["key"]) <= 256
                            or not isinstance(item.get("value"), str) or not 1 <= len(item["value"]) <= 1024
                            or item.get("type", "phoneme") not in ("alias", "phoneme")
                            or ("case_sensitive" in item and not isinstance(item["case_sensitive"], bool))
                            or any(marker in item["key"] + item["value"] for marker in ("<|phoneme_start|>", "<|phoneme_end|>"))):
                        raise ValueError("invalid pronunciation rule")
                    if item.get("type") == "alias" and (item["key"] != item["key"].strip()
                            or re.search(r"[\x00-\x1f<>()[\]]", item["key"])
                            or "<|" in item["value"] or "|>" in item["value"]):
                        raise ValueError("invalid alias rule")
            else:
                raise ValueError("invalid pronunciation dictionary")
        if len(kinds) > 1:
            raise ValueError("cannot mix inline and reference dictionaries")
        body["pronunciation_dictionary"] = dictionaries
    return body


def parse_sse(response) -> tuple[bytes, list[dict]]:
    chunks = []
    latest: dict[int, dict] = {}
    data: list[str] = []
    name = "message"

    def consume() -> None:
        if not data:
            return
        if name == "error":
            raise ValueError("Fish timestamp stream failed")
        if name != "message":
            return
        event = json.loads("\n".join(data))
        chunks.append(base64.b64decode(event["audio_base64"], validate=True))
        if event.get("alignment") is not None:
            latest[int(event["chunk_seq"])] = event

    for raw in response:
        line = raw.decode("utf-8").rstrip("\r\n")
        if not line:
            consume()
            data = []
            name = "message"
        elif line.startswith("event:"):
            name = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip())
    consume()
    timeline = []
    for seq, event in sorted(latest.items()):
        offset = float(event["chunk_audio_offset_sec"])
        for segment in event["alignment"]["segments"]:
            timeline.append({"text": segment["text"], "start": segment["start"] + offset,
                             "end": segment["end"] + offset, "chunk_seq": seq})
    return b"".join(chunks), timeline


def finalized_wav(audio: bytes, rate: int) -> bytes:
    data = bytearray(audio)
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("not a WAV")
    # A variable-length fshw chunk shifts the data header. The RIFF size
    # is the streaming data sentinel plus the offset of that header.
    riff_size = int.from_bytes(data[4:8], "little")
    if riff_size == 0xffffffff:
        data[4:8] = (len(data) - 8).to_bytes(4, "little")
    at = 12
    while at + 8 <= len(data):
        size = int.from_bytes(data[at + 4:at + 8], "little")
        if data[at:at + 4] == b"data":
            if size == 0xffffffff or (size == 0xffffff00 and riff_size == size + at):
                if (len(data) - at - 8) % 2:
                    raise ValueError('incomplete Fish audio frame')
                data[4:8] = (len(data) - 8).to_bytes(4, 'little')
                data[at + 4:at + 8] = (len(data) - at - 8).to_bytes(4, "little")
            break
        at += 8 + size + size % 2
    with wave.open(io.BytesIO(data), "rb") as wav:
        if ((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, rate)
                or not wav.getnframes() or len(wav.readframes(wav.getnframes())) != wav.getnframes() * 2):
            raise ValueError("invalid or truncated Fish WAV")
    return bytes(data)


def render_segment(text: str, voice_id: str | list[str], out_path: Path, *, api_key: str = "", model: str = "",
                   language: str = "", voice_config: dict | None = None) -> Path:
    config = {**settings(), **(voice_config or {})}
    model = model or option("MODEL")
    allowed = config.get("allowed_models") or option("ALLOWED_MODELS").split(",")
    if not model or model not in allowed:
        raise ValueError("Fish model must be in FISH_ALLOWED_MODELS, refreshed from the official catalog")
    if isinstance(voice_id, list) and model not in (config.get("dialogue_models") or option("DIALOGUE_MODELS").split(",")):
        raise ValueError("Fish native dialogue requires a model in FISH_DIALOGUE_MODELS")
    key = api_key or option("API_KEY")
    if not key:
        raise ValueError("FISH_API_KEY is required")
    out = Path(out_path)
    fmt = {".wav": "wav", ".pcm": "pcm", ".mp3": "mp3", ".opus": "opus"}.get(out.suffix.lower())
    if not fmt:
        raise ValueError("Fish output must be WAV, PCM, MP3 or Opus")
    mode = config.get("mode", "speech")
    if mode not in ("speech", "timestamps"):
        raise ValueError("Fish mode must be speech or timestamps")
    body = payload(text, voice_id or option("VOICE"), fmt, config, language or option("LANGUAGE"))
    # Free variants reject speed overrides, including inherited environment
    # defaults. Episode pacing still runs in the local mastering stage.
    if model.endswith('-free') and 'prosody' in body:
        body['prosody'].pop('speed', None)
        if not body['prosody']:
            del body['prosody']
    request = urllib.request.Request(BASE + ("/v1/tts/stream/with-timestamp" if mode == "timestamps" else "/v1/tts"),
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"), method="POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "model": model})
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            audio, timeline = parse_sse(response) if mode == "timestamps" else (response.read(), [])
        if fmt == "wav":
            audio = finalized_wav(audio, body["sample_rate"])
        elif not audio or (fmt == "pcm" and len(audio) % 2):
            raise ValueError("empty or malformed Fish audio")
        elif fmt == "opus" and not audio.startswith(b"OggS"):
            raise ValueError("invalid Opus response")
        elif fmt == "mp3" and not (audio.startswith(b"ID3") or audio[0] == 255):
            raise ValueError("invalid MP3 response")
    except urllib.error.HTTPError as exc:
        if exc.code >= 500 or exc.code == 408:
            raise SynthesisUnknown(f"Fish HTTP {exc.code}; outcome UNKNOWN, do not retry") from None
        if exc.code == 400 and exc.fp is not None:
            try:
                reason = exc.read(4096).lower()
            except OSError:
                reason = b''
            if b'prosody.speed' in reason:
                raise SynthesisRejected('Fish HTTP 400: prosody.speed unsupported') from None
        raise SynthesisRejected(f"Fish request rejected: HTTP {exc.code}") from None
    except Exception as exc:
        raise SynthesisUnknown("Fish outcome UNKNOWN; do not retry automatically") from exc
    temporary = None
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=out.parent, suffix=out.suffix, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(audio)
        temporary.replace(out)
        out.with_suffix(out.suffix + ".metadata.json").write_text(json.dumps({
            "provider": "fish", "model": model, "voice": body["reference_id"], "request": body,
            "mode": mode, "timeline": timeline, "outcome": "SUCCEEDED"}, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        raise SynthesisUnknown("Fish audio received but not fully saved; outcome UNKNOWN, do not retry") from None
    finally:
        if temporary and temporary.exists():
            temporary.unlink(missing_ok=True)
    return out


def render_config(cfg: dict) -> None:
    out = Path(cfg["out"])
    out.parent.mkdir(parents=True, exist_ok=True)
    voices = cfg.get("voices") or {}
    segments = [s for s in cfg.get("segments", []) if str(s.get("text", "")).strip()]
    if not segments:
        raise ValueError("no Fish segments")
    global_config = {**settings(), **(cfg.get("voice_config") or {})}
    model = cfg.get("model") or option("MODEL")
    if model not in (global_config.get("allowed_models") or option("ALLOWED_MODELS").split(",")):
        raise ValueError("Fish model must be in FISH_ALLOWED_MODELS")
    rate = int(global_config.get("sample_rate", 44100))
    prepared = []
    for segment in segments:
        speaker = str(segment.get("speaker") or "solo")
        voice = voices.get(speaker) or option("VOICE")
        config = {**global_config, **(cfg.get("voice_configs") or {}).get(speaker, {})}
        if isinstance(voice, dict):
            config.update(voice.get("voice_config") or {})
            config["speed"] = voice.get("speed", cfg.get("speed", config.get("speed", 1)))
            voice = voice.get("timbre") or option("VOICE")
        config["sample_rate"] = rate
        gap = number(segment.get("gap_ms", cfg.get("gap_ms", 220)), 0, 10000, "gap_ms")
        payload(str(segment["text"]), str(voice), "wav", config, cfg.get("language", ""))
        prepared.append((speaker, str(voice), config, gap, str(segment["text"])))
    if cfg.get("native_dialogue"):
        dialogue_models = global_config.get("dialogue_models") or option("DIALOGUE_MODELS").split(",")
        if model not in dialogue_models:
            raise ValueError("native dialogue requires a model in FISH_DIALOGUE_MODELS")
        ids: list[str] = []
        texts = []
        for _, voice, _, _, text in prepared:
            if voice not in ids:
                ids.append(voice)
            texts.append(f"<|speaker:{ids.index(voice)}|>{text}")
        render_segment("".join(texts), ids, out, model=model, language=cfg.get("language", ""), voice_config=global_config)
        return
    if out.suffix.lower() != ".wav":
        raise ValueError("per-turn pipeline output must be WAV")
    frames = []
    timing: list[dict] = []
    cursor = 0.0
    with tempfile.TemporaryDirectory(prefix="fish-", dir=out.parent) as directory:
        for index, (speaker, voice, config, gap, text) in enumerate(prepared):
            part = render_segment(text, voice, Path(directory) / f"{index}.wav", model=model,
                                  language=cfg.get("language", ""), voice_config=config)
            with wave.open(str(part), "rb") as wav:
                frame = wav.readframes(wav.getnframes())
            duration = len(frame) / (rate * 2)
            timing.append({"speaker": speaker, "start": cursor, "end": cursor + duration, "text": text})
            frames.append(frame)
            cursor += duration
            if index < len(segments) - 1:
                frames.append(b"\0\0" * int(rate * gap / 1000))
                cursor += gap / 1000
        temporary = Path(directory) / "joined.wav"
        with wave.open(str(temporary), "wb") as wav:
            wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
            wav.writeframes(b"".join(frames))
        temporary.replace(out)
    durations = [t["end"] - t["start"] + (prepared[i][3] / 1000 if i < len(prepared) - 1 else 0) for i, t in enumerate(timing)]
    out.with_suffix(".timing.json").write_text(json.dumps(durations), encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps({"engine": "fish", "turns": durations, "timeline": timing,
        "sample_rate": rate, "duration_s": cursor}, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    from sys import path
    path.insert(0, str(Path(__file__).resolve().parent.parent))
    from vozonda_api.config import env
    for name in ("API_KEY", "MODEL", "VOICE", "ALLOWED_MODELS", "DIALOGUE_MODELS", "OPTIONS", "LATENCY", "SPEED", "LANGUAGE"):
        if not option(name):
            value = env("FISH_" + name)
            if value:
                os.environ["FISH_" + name] = value
    try:
        render_config(json.loads(args.config.read_text(encoding="utf-8")))
    except (ValueError, RuntimeError, TypeError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
