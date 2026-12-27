"""Content adapter for the registered ElevenLabs provider's real WAV output."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .config import ContentSettings
from .errors import AudioError, ProviderUnknown


@dataclass
class ElevenLabsRenderer:
    voice: str = ""
    model: str = ""
    language: str = "fa"
    speaker_voices: dict[str, str] = field(default_factory=dict)
    voice_config: dict = field(default_factory=dict)
    name: str = "elevenlabs"
    state: str = "external"

    def __post_init__(self) -> None:
        from ..render_elevenlabs import configured_options

        self.voice_config = {**configured_options(), "language": self.language, **self.voice_config}

    def available(self) -> bool:
        from ..providers.elevenlabs import _get_api_key

        return bool(_get_api_key() and self.model and (self.voice or self.speaker_voices))

    def render(self, text: str, out_path: Path) -> None:
        self.render_for_speaker(text, out_path, "")

    def render_for_speaker(self, text: str, out_path: Path, speaker: str) -> None:
        from ..providers.elevenlabs import render_segment
        from ..render_elevenlabs import SynthesisUnknown

        options = {key: value for key, value in self.voice_config.items() if key != "language"}
        try:
            render_segment(
                text, self.speaker_voices.get(speaker) or self.voice, out_path,
                model=self.model, language=self.voice_config.get("language", self.language),
                **options,
            )
        except SynthesisUnknown as exc:
            raise ProviderUnknown(str(exc)) from exc
        except (RuntimeError, ValueError) as exc:
            raise AudioError(str(exc)) from exc


def configured_renderer(settings: ContentSettings) -> ElevenLabsRenderer:
    from ..render_elevenlabs import configured_options, option

    extra = settings.extra.get("elevenlabs", {})
    if not isinstance(extra, dict):
        raise TypeError("CONTENT_EXTRA.elevenlabs must be an object")
    allowed = {"stability", "similarity_boost", "style", "speed", "clone_strength", "use_speaker_boost",
               "seed", "apply_text_normalization", "output_format", "control_profile"}
    if set(extra) - allowed:
        raise ValueError("CONTENT_EXTRA.elevenlabs contains unsupported options")
    return ElevenLabsRenderer(
        voice=settings.tts_voice or option("VOICE"),
        model=settings.tts_http_model or option("MODEL"),
        language=settings.language,
        speaker_voices=dict(settings.speaker_voices),
        voice_config={**configured_options(), "language": settings.language, **extra},
    )
