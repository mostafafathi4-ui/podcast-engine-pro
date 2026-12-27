"""Content-layer adapter for Speechify's registered cloud renderer."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from ..render_speechify import boolean, option
from ..voices import default_cast_for
from .config import ContentSettings
from .errors import AudioError, ProviderUnknown


@dataclass
class SpeechifyRenderer:
    voice: str = ""
    model: str = ""
    language: str = ""
    speaker_voices: dict[str, str] = field(default_factory=dict)
    voice_config: dict = field(default_factory=dict)
    name: str = "speechify"
    state: str = "external"

    def available(self) -> bool:
        return bool(option("API_KEY") and self.model and (self.voice or self.speaker_voices))

    def render(self, text: str, out_path: Path) -> None:
        self.render_for_speaker(text, out_path, "")

    def render_for_speaker(self, text: str, out_path: Path, speaker: str) -> None:
        from ..providers.speechify import render_segment
        from ..render_speechify import SynthesisUnknown

        try:
            render_segment(text, self.speaker_voices.get(speaker) or self.voice, out_path,
                           model=self.model, language=self.language, voice_config=self.voice_config)
        except SynthesisUnknown as exc:
            raise ProviderUnknown(str(exc)) from exc
        except (RuntimeError, ValueError) as exc:
            raise AudioError(str(exc)) from exc


def configured_renderer(settings: ContentSettings) -> SpeechifyRenderer:
    language = settings.language.lower().split("-")[0]
    casts = default_cast_for("speechify")
    cast = casts.get(language) or casts["en"]
    configured_voices = json.loads(option(f"SPEAKER_VOICES_{language.upper()}", "{}"))
    voice = settings.tts_voice or option(f"VOICE_{language.upper()}") or option("VOICE") or cast["solo"]
    speaker_voices = {key: value for role, value in cast.items() for key in (role, role.upper())}
    speaker_voices.update({"solo": voice, "SOLO": voice})
    speaker_voices.update(configured_voices)
    speaker_voices.update(settings.speaker_voices)
    return SpeechifyRenderer(
        voice=voice, model=settings.tts_http_model or option("MODEL"),
        language=settings.language, speaker_voices=speaker_voices,
        voice_config={
            "language": settings.language, "mode": option("MODE", "speech"),
            "rate": option("RATE"), "pitch": option("PITCH"), "volume": option("VOLUME"),
            "text_normalization": boolean("TEXT_NORMALIZATION"),
            "loudness_normalization": boolean("LOUDNESS_NORMALIZATION"),
            "pronunciations": json.loads(option("PRONUNCIATIONS", "[]")),
        },
    )
