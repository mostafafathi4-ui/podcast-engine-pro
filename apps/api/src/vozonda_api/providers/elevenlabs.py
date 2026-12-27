"""ElevenLabs cloud provider. Discovery never imports the optional SDK."""

from __future__ import annotations

import os
from pathlib import Path

from ..config import VOZONDA_SECRETS_DIR
from ..plugins.types import Permission, PluginKind, PluginMeta

META = PluginMeta(
    id="elevenlabs",
    kind=PluginKind.TTS_ENGINE,
    label="elevenlabs (cloud, Persian voices)",
    permissions=frozenset({Permission.NETWORK, Permission.SUBPROCESS}),
    supports_instructions=False,
    supports_emotion_instructions=False,
    supports_paralinguistic_tags=True,
    ui_badge="cloud / Persian",
    ui_fix_hint="Set ELEVENLABS_API_KEY and ELEVENLABS_MODEL in .env.local",
    renderer="render_elevenlabs.py",
    license="ElevenLabs service terms (commercial rights depend on subscription and voice)",
)


def _get_api_key() -> str:
    for name in ("VOZONDA_ELEVENLABS_API_KEY", "ELEVENLABS_API_KEY"):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    try:
        return (VOZONDA_SECRETS_DIR / "elevenlabs_api.key").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def is_installed() -> bool:
    """Configuration availability, not a paid synthesis health check."""
    return bool(_get_api_key() and (
        os.environ.get("VOZONDA_ELEVENLABS_MODEL") or os.environ.get("ELEVENLABS_MODEL")
    ))


def render_segment(text: str, voice_id: str, out_path: Path, **kwargs) -> Path:
    from ..render_elevenlabs import render_segment as render

    return render(text, voice_id, out_path, api_key=_get_api_key(), **kwargs)
