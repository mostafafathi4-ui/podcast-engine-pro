"""Stdlib-only ElevenLabs renderer: --config {segments, voices, out, gap_ms}.

One paid POST per nonempty turn, with no automatic retry. PCM is wrapped as
real mono WAV, not MP3 bytes with a .wav suffix. Models/voices are settings.
"""

from __future__ import annotations

import argparse
import http.client
import io
import json
import math
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request
import wave
from pathlib import Path
from typing import Any

# Capability profiles are settings, not model-name routing. Select the profile
# from current documentation/discovery when configuring a model.
PROFILES = {
    "stability_only": {"stability"},
    "similarity": {"stability", "similarity_boost", "clone_strength"},
    "legacy": {"stability", "similarity_boost", "style", "speed", "use_speaker_boost"},
}
NUMERIC_CONTROLS = {
    "stability": (0.0, 1.0), "similarity_boost": (0.0, 1.0),
    "style": (0.0, 1.0), "speed": (0.7, 1.2), "clone_strength": (0.0, 1.0),
}


class SynthesisUnknown(RuntimeError):
    """The service might have charged the request. Never retry blindly."""


class SynthesisRejected(RuntimeError):
    """The service rejected the request."""


def option(name: str, default: str = "") -> str:
    return (os.environ.get(f"VOZONDA_ELEVENLABS_{name}") or
            os.environ.get(f"ELEVENLABS_{name}") or default).strip()


def get_api_key() -> str:
    key = option("API_KEY")
    if key:
        return key
    # config is stdlib-only and safe under an isolated renderer interpreter.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from vozonda_api.config import VOZONDA_SECRETS_DIR

    try:
        return (VOZONDA_SECRETS_DIR / "elevenlabs_api.key").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def configured_options() -> dict[str, Any]:
    """Resolve effective options once; also used by content cache identity."""
    values: dict[str, Any] = {
        "control_profile": option("CONTROL_PROFILE", "stability_only"),
        "stability": float(option("STABILITY", "0.5")),
        "apply_text_normalization": option("TEXT_NORMALIZATION", "auto"),
    }
    for name in NUMERIC_CONTROLS.keys() - {"stability"}:
        if raw := option(name.upper()):
            values[name] = float(raw)
    if raw := option("USE_SPEAKER_BOOST"):
        if raw.lower() not in ("true", "false"):
            raise ValueError("USE_SPEAKER_BOOST must be true or false")
        values["use_speaker_boost"] = raw.lower() == "true"
    if raw := option("SEED"):
        values["seed"] = int(raw)
    if raw := option("OUTPUT_FORMAT"):
        values["output_format"] = raw
    return values


def output_spec(out: Path, fmt: str) -> tuple[str, int]:
    """Only supported containers, never raw PCM disguised as WAV."""
    fmt = fmt or ("pcm_24000" if out.suffix.lower() == ".wav" else "mp3_44100_128")
    if re.fullmatch(r"(?:pcm|wav)_(8000|16000|22050|24000|32000|44100|48000)", fmt):
        suffix, rate = ".wav", int(fmt.split("_")[1])
    elif re.fullmatch(r"mp3_(?:22050_32|24000_48|44100_(?:32|64|96|128|192))", fmt):
        suffix, rate = ".mp3", int(fmt.split("_")[1])
    elif re.fullmatch(r"opus_48000_(?:32|64|96|128|192)", fmt):
        suffix, rate = ".opus", 48000
    else:
        raise ValueError("unsupported output_format (use documented PCM/WAV, MP3 or Opus)")
    if out.suffix.lower() != suffix:
        raise ValueError(f"output_format requires {suffix} output")
    return fmt, rate


def prepare_request(
    text: str, voice_id: str, out_path: Path, *, api_key: str = "",
    model: str = "", language: str = "", stability: float | None = None,
    similarity_boost: float | None = None, style: float | None = None,
    speed: float | None = None, use_speaker_boost: bool | None = None,
    clone_strength: float | None = None, seed: int | None = None,
    apply_text_normalization: str | None = None, output_format: str | None = None,
    control_profile: str | None = None, **unsupported: Any,
) -> tuple[urllib.request.Request, str, int]:
    """Validate entirely offline, before any potentially billable request."""
    if unsupported:
        raise ValueError("unsupported ElevenLabs option")
    if not text.strip():
        raise ValueError("text must not be empty")
    voice_id = voice_id or option("VOICE")
    if not re.fullmatch(r"[A-Za-z0-9]{20}", voice_id):
        raise ValueError("ElevenLabs requires a valid 20-character voice ID")
    model = model or option("MODEL")
    if not model:
        raise ValueError("ELEVENLABS_MODEL is not configured")
    key = api_key or get_api_key()
    if not key:
        raise ValueError("ELEVENLABS_API_KEY is not configured")
    effective = configured_options()
    overrides = {
        "stability": stability, "similarity_boost": similarity_boost, "style": style,
        "speed": speed, "use_speaker_boost": use_speaker_boost, "clone_strength": clone_strength,
        "seed": seed, "apply_text_normalization": apply_text_normalization,
        "output_format": output_format, "control_profile": control_profile,
    }
    effective.update({k: v for k, v in overrides.items() if v is not None})
    profile = effective["control_profile"]
    if profile not in PROFILES:
        raise ValueError("unknown control_profile")
    voice_settings = {}
    for name in (*NUMERIC_CONTROLS, "use_speaker_boost"):
        if name not in effective:
            continue
        if name not in PROFILES[profile]:
            raise ValueError(f"{name} is not supported by the configured control_profile")
        value = effective[name]
        if name == "use_speaker_boost":
            if not isinstance(value, bool):
                raise ValueError("use_speaker_boost must be a boolean")
        else:
            low, high = NUMERIC_CONTROLS[name]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{name} must be a finite number")
            if not low <= value <= high:
                raise ValueError(f"{name} must be between {low} and {high}")
        voice_settings[name] = value
    # This conservative profile also accommodates models with discrete stability.
    if profile == "stability_only" and voice_settings["stability"] not in (0.0, 0.5, 1.0):
        raise ValueError("stability_only requires stability 0, 0.5 or 1")
    normalization = effective["apply_text_normalization"]
    if normalization not in ("auto", "on", "off"):
        raise ValueError("apply_text_normalization must be auto, on or off")
    seed = effective.get("seed")
    if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 4294967295):
        raise ValueError("seed must be an integer between 0 and 4294967295")
    out = Path(out_path)
    fmt, rate = output_spec(out, effective.get("output_format", ""))
    payload: dict = {
        "text": text.strip(), "model_id": model,
        "voice_settings": voice_settings, "apply_text_normalization": normalization,
    }
    if seed is not None:
        payload["seed"] = seed
    language = language or option("LANGUAGE")
    if language and language != "auto":
        if not re.fullmatch(r"[a-z]{2,3}", language):
            raise ValueError("language must be an ISO 639 code or auto")
        payload["language_code"] = language
    request = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format={fmt}",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"xi-api-key": key, "Content-Type": "application/json"}, method="POST",
    )
    return request, fmt, rate


def valid_mp3_signature(audio: bytes) -> bool:
    """Recognize an MPEG Layer III header, optionally after an ID3v2 tag.

    This is a container/signature check, not a full compressed-audio decoder.
    Reject truncated/invalid ID3 headers rather than trusting three magic bytes.
    """
    offset = 0
    if audio.startswith(b"ID3"):
        if len(audio) < 10 or audio[3] not in (2, 3, 4) or audio[4] == 255:
            return False
        if any(value & 0x80 for value in audio[6:10]):
            return False
        size = 0
        for value in audio[6:10]:
            size = (size << 7) | value
        offset = 10 + size
        if audio[3] == 4 and audio[5] & 0x10:  # Optional ID3v2.4 footer.
            offset += 10
    if len(audio) < offset + 5:
        return False
    first, second, third = audio[offset:offset + 3]
    valid_header = (
        first == 255 and second & 0xE0 == 0xE0
        and (second >> 3) & 3 != 1  # Reserved MPEG version.
        and (second >> 1) & 3 == 1  # Layer III, not MP1/MP2.
        and (third >> 4) not in (0, 15)  # API output is not free-format MP3.
        and (third >> 2) & 3 != 3  # Reserved sample rate.
    )
    if not valid_header:
        return False
    version = (second >> 3) & 3
    bitrates = ((0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
                if version == 3 else (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160))
    rate = (44100, 48000, 32000)[(third >> 2) & 3] // {3: 1, 2: 2, 0: 4}[version]
    frame_size = (144000 if version == 3 else 72000) * bitrates[third >> 4] // rate + ((third >> 1) & 1)
    return len(audio) >= offset + frame_size


def valid_opus_signature(audio: bytes) -> bool:
    """Require a complete initial Ogg page with an Opus identification packet."""
    if len(audio) < 28 or not audio.startswith(b"OggS\x00") or not audio[5] & 2:
        return False
    count = audio[26]
    body = 27 + count
    if not count or len(audio) < body:
        return False
    lacing = audio[27:body]
    if len(audio) < body + sum(lacing) or lacing[0] < 19:
        return False
    if audio[body:body + 8] != b"OpusHead":
        return False
    # Current Opus identification packets have version 1 and >=1 channel.
    return len(audio) >= body + 19 and 0 < audio[body + 8] < 16 and audio[body + 9] > 0


def render_segment(text: str, voice_id: str, out_path: Path, **kwargs: Any) -> Path:
    request, fmt, rate = prepare_request(text, voice_id, out_path, **kwargs)
    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            audio = response.read()
    except urllib.error.HTTPError as exc:
        # Response bodies can echo input/credentials. Do not expose them.
        if exc.code >= 500 or exc.code == 408:
            raise SynthesisUnknown(f"ElevenLabs HTTP {exc.code}; outcome UNKNOWN, do not retry") from None
        raise SynthesisRejected(f"ElevenLabs request rejected: HTTP {exc.code}") from None
    except (OSError, TimeoutError, http.client.HTTPException) as exc:
        raise SynthesisUnknown("ElevenLabs outcome UNKNOWN; do not retry automatically") from exc
    if not audio:
        raise SynthesisUnknown("ElevenLabs returned empty audio; outcome UNKNOWN, do not retry")
    if fmt.startswith("pcm_"):
        if len(audio) % 2:
            raise SynthesisUnknown("Invalid PCM response; outcome UNKNOWN, do not retry")
        data = io.BytesIO()
        with wave.open(data, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(rate)
            wav.writeframes(audio)
        audio = data.getvalue()
    elif fmt.startswith("wav_"):
        try:
            with wave.open(io.BytesIO(audio), "rb") as wav:
                if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (rate, 1, 2):
                    raise ValueError("unexpected WAV encoding")
                if not wav.getnframes() or len(wav.readframes(wav.getnframes())) != wav.getnframes() * 2:
                    raise ValueError("empty or truncated WAV")
        except (wave.Error, EOFError, ValueError):
            raise SynthesisUnknown("Invalid WAV response; outcome UNKNOWN, do not retry") from None
    elif fmt.startswith("mp3_") and not valid_mp3_signature(audio):
        raise SynthesisUnknown("Invalid MP3 response; outcome UNKNOWN, do not retry")
    elif fmt.startswith("opus_") and not valid_opus_signature(audio):
        raise SynthesisUnknown("Invalid Opus response; outcome UNKNOWN, do not retry")
    out = Path(out_path)
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(audio)
    except OSError:
        raise SynthesisUnknown("Audio received but could not be saved; outcome UNKNOWN, do not retry") from None
    return out


def render_config(config: dict) -> None:
    out = Path(config["out"])
    voices = config.get("voices", {})
    language = str(config.get("language") or option("LANGUAGE"))
    language = {"persian": "fa", "farsi": "fa", "english": "en"}.get(language.lower(), language)
    timings = []
    pieces = []
    options = dict(config.get("voice_settings", {}))
    if set(options) - {*NUMERIC_CONTROLS, "use_speaker_boost"}:
        raise ValueError("voice_settings contains unsupported controls")
    for name in ("output_format", "seed", "apply_text_normalization", "control_profile"):
        if name in config:
            options[name] = config[name]
    # Preflight every segment, including later voices/gaps, before billing turn 1.
    fmt, rate = output_spec(out, str(options.get("output_format") or option("OUTPUT_FORMAT", "pcm_24000")))
    options["output_format"] = fmt
    prepared = []
    for segment in config.get("segments", []):
        text = segment.get("text", "").strip()
        if not text:
            prepared.append(("", "", 0))
            continue
        voice = voices.get(segment.get("speaker", "solo"), {})
        voice_id = voice if isinstance(voice, str) else voice.get("timbre", "")
        gap_ms = int(segment.get("gap_ms", config.get("gap_ms", 200)))
        if not 0 <= gap_ms <= 10000:
            raise ValueError("gap_ms must be between 0 and 10000")
        prepare_request(text, voice_id, out, model=config.get("model", ""), language=language, **options)
        prepared.append((text, voice_id, gap_ms))
    if not any(text for text, _, _ in prepared):
        raise ValueError("no nonempty segments")
    if not fmt.startswith(("pcm_", "wav_")):
        raise ValueError("multi-turn renderer requires PCM/WAV output")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="elevenlabs-", dir=out.parent) as folder:
        for index, (text, voice_id, gap_ms) in enumerate(prepared):
            if not text:
                timings.append(0.0)
                continue
            target = Path(folder) / f"{index}.wav"
            render_segment(text, voice_id, target, model=config.get("model", ""), language=language, **options)
            with wave.open(str(target), "rb") as wav:
                frames = wav.readframes(wav.getnframes())
            frames += b"\0\0" * int(rate * gap_ms / 1000)
            pieces.append(frames)
            timings.append(len(frames) / (rate * 2))
    with wave.open(str(out), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"".join(pieces))
    out.with_suffix(".timing.json").write_text(json.dumps(timings), encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps({
        "engine": "elevenlabs", "turns": timings, "sample_rate": rate, "duration_s": sum(timings),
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
