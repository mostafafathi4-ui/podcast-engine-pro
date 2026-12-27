"""Fish Audio content adapter, sharing the core cloud renderer."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from ..render_fish import option, settings
from ..voices import default_cast_for
from .config import ContentSettings
from .errors import AudioError, ProviderUnknown


@dataclass
class FishRenderer:
    voice: str = ""
    model: str = ""
    speaker_voices: dict[str, str] = field(default_factory=dict)
    voice_config: dict = field(default_factory=dict)
    name: str = "fish"
    state: str = "external"

    def available(self) -> bool:
        return bool(option("API_KEY") and self.model and self.voice)

    def render(self, text: str, out_path: Path) -> None:
        self.render_for_speaker(text, out_path, "")

    def render_for_speaker(self, text: str, out_path: Path, speaker: str) -> None:
        from ..providers.fish import render_segment
        from ..render_fish import SynthesisUnknown
        try:
            render_segment(text, self.speaker_voices.get(speaker) or self.voice, out_path,
                           model=self.model, language=self.voice_config.get("language", ""), voice_config=self.voice_config)
        except SynthesisUnknown as exc:
            raise ProviderUnknown(str(exc)) from exc
        except (ValueError, RuntimeError) as exc:
            raise AudioError(str(exc)) from exc


def configured_renderer(config: ContentSettings) -> FishRenderer:
    language = config.language.lower().split("-")[0]
    casts = default_cast_for("fish")
    cast = casts.get(language) or casts["en"]
    voices = {key: value for role, value in cast.items() for key in (role, role.upper())}
    voices.update(json.loads(option(f"SPEAKER_VOICES_{language.upper()}", "{}")))
    voice = config.tts_voice or option(f"VOICE_{language.upper()}") or option("VOICE") or cast["solo"]
    voices.update(solo=voice, SOLO=voice)
    voices.update(config.speaker_voices)
    extra = config.extra.get("fish", {})
    if not isinstance(extra, dict):
        raise TypeError("CONTENT_EXTRA.fish must be an object")
    return FishRenderer(voice=voice, model=config.tts_http_model or option("MODEL"), speaker_voices=voices,
                        voice_config={**settings(), "language": config.language, **extra})
