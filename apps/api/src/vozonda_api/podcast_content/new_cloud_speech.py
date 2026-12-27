"""Content adapters for the CAMB and TTS.ai registered renderer seams.

Configuration is resolved on the server. Discovery never calls a speech API;
an installed adapter is not proof of entitlement or successful generation.
"""

from __future__ import annotations

import importlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from .config import ContentSettings
from .errors import AudioError, ProviderUnknown

_ENGINES = frozenset({"camb", "tts_ai"})


@dataclass
class NewCloudSpeechRenderer:
    name: str
    voice: str = ""
    model: str = ""
    language: str = ""
    speaker_voices: dict[str, str] = field(default_factory=dict)
    voice_config: dict = field(default_factory=dict)
    state: str = "external"

    def _module(self):
        if self.name not in _ENGINES:
            raise AudioError("unsupported registered cloud speech adapter")
        return importlib.import_module(f"vozonda_api.render_{self.name}")

    def available(self) -> bool:
        renderer = self._module()
        provider = importlib.import_module(f"vozonda_api.providers.{self.name}")
        installed = provider.is_installed()
        if not (self.model and (self.voice or self.speaker_voices)):
            return False
        try:
            if hasattr(renderer, "payload"):
                # Content overrides can be valid without a core default voice.
                # Validate the actual selected configuration, not global casting.
                if not renderer.option("API_KEY"):
                    return False
                for voice in set(self.speaker_voices.values()) | ({self.voice} if self.voice else set()):
                    renderer.payload("configuration check", voice, self.model, "wav", self.voice_config, self.language)
            elif not installed:
                return False
        except (ValueError, TypeError, OSError):
            return False
        return True

    def render(self, text: str, out_path: Path) -> None:
        self.render_for_speaker(text, out_path, "")

    def render_for_speaker(self, text: str, out_path: Path, speaker: str) -> None:
        renderer = self._module()
        provider = importlib.import_module(f"vozonda_api.providers.{self.name}")
        try:
            provider.render_segment(
                text, self.speaker_voices.get(speaker) or self.voice, out_path,
                model=self.model, language=self.language, voice_config=dict(self.voice_config),
            )
        except renderer.SynthesisUnknown as exc:
            raise ProviderUnknown(str(exc)) from exc
        except (OSError, RuntimeError, ValueError, TypeError) as exc:
            raise AudioError(str(exc)) from exc


def configured_renderer(engine: str, settings: ContentSettings) -> NewCloudSpeechRenderer:
    if engine not in _ENGINES:
        raise AudioError("unsupported registered cloud speech adapter")
    renderer = importlib.import_module(f"vozonda_api.render_{engine}")
    language = settings.language.lower().split("-")[0]
    try:
        options = (renderer.settings() if hasattr(renderer, "settings")
                   else json.loads(renderer.option("VOICE_CONFIG", "{}")))
        voices = json.loads(renderer.option(f"SPEAKER_VOICES_{language.upper()}", "{}"))
    except (TypeError, ValueError) as exc:
        raise AudioError(f"{engine}: voice configuration must be JSON objects") from exc
    if not isinstance(options, dict) or not isinstance(voices, dict):
        raise AudioError(f"{engine}: voice configuration must be JSON objects")
    if any(not isinstance(k, str) or not isinstance(v, str) for k, v in voices.items()):
        raise AudioError(f"{engine}: speaker voice IDs must be strings")
    voice = settings.tts_voice or renderer.option(f"VOICE_{language.upper()}") or renderer.option("VOICE")
    configured = {"solo": voice, "SOLO": voice} if voice else {}
    configured.update(voices)
    configured.update(settings.speaker_voices)
    return NewCloudSpeechRenderer(
        name=engine, voice=voice, model=settings.tts_http_model or renderer.option("MODEL"),
        language=settings.language, speaker_voices=configured,
        voice_config=dict(options),
    )
