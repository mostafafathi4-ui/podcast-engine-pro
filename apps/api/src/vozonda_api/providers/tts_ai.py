"""TTS.ai discovery. No SDK, network, or model imports at discovery time."""
from __future__ import annotations

from pathlib import Path

from ..plugins.types import Permission, PluginKind, PluginMeta
from ..render_tts_ai import catalog, option, payload, settings

META = PluginMeta(
    id="tts_ai", kind=PluginKind.TTS_ENGINE, label="tts.ai (cloud)",
    permissions=frozenset({Permission.NETWORK, Permission.SUBPROCESS}),
    supports_instructions=False, supports_emotion_instructions=False,
    supports_paralinguistic_tags=False, ui_badge="cloud / configurable model",
    ui_fix_hint="Set TTS_AI_API_KEY, TTS_AI_MODEL and TTS_AI_ALLOWED_MODELS in .env.local",
    renderer="render_tts_ai.py", license="TTS.ai terms and model/voice-specific restrictions",
    commercial_use=False,  # Conservative for the only exposed preset, Amir.
)

# Only the catalog-backed native Persian preset. No invented female or Rob.
SPEAKERS = [
    {"id": "fa_IR-amir-medium", "label": "Amir (m, Persian, non-commercial)", "native": "Persian"},
]


def is_installed() -> bool:
    if not option("API_KEY"):
        return False
    try:
        payload("probe", option("VOICE_FA") or option("VOICE") or SPEAKERS[0]["id"],
                option("MODEL"), "wav", settings(), option("LANGUAGE"))
    except (ValueError, TypeError):
        return False
    return True


def render_segment(text: str, voice_id: str, out_path: Path, **kwargs) -> Path:
    from ..render_tts_ai import render_segment as render

    return render(text, voice_id, out_path, **kwargs)


__all__ = ["META", "SPEAKERS", "catalog", "is_installed", "render_segment"]
