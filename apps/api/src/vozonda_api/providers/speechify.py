"""Speechify cloud TTS provider. Discovery does not import the SDK or use HTTP."""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

from ..plugins.types import Permission, PluginKind, PluginMeta
from ..render_speechify import option

META = PluginMeta(
    id="speechify", kind=PluginKind.TTS_ENGINE, label="speechify (cloud, native Persian voices)",
    permissions=frozenset({Permission.NETWORK, Permission.SUBPROCESS}),
    supports_instructions=False, supports_emotion_instructions=False,
    supports_paralinguistic_tags=False, ui_badge="cloud / Persian",
    ui_fix_hint="Set SPEECHIFY_API_KEY and SPEECHIFY_MODEL in .env.local",
    renderer="render_speechify.py", license="Speechify service terms (plan and voice dependent)",
)


def is_installed() -> bool:
    return bool(option("API_KEY") and option("MODEL"))


def render_segment(text: str, voice_id: str, out_path: Path, **kwargs) -> Path:
    from ..render_speechify import render_segment as render

    return render(text, voice_id, out_path, **kwargs)


def catalog(kind: str) -> dict | list:
    endpoint = {"models": "audio/models", "voices": "voices"}[kind]
    req = urllib.request.Request(f"https://api.speechify.ai/v1/{endpoint}", headers={
        "Authorization": f"Bearer {option('API_KEY')}", "Speechify-Caller": "vozonda",
    })
    with urllib.request.urlopen(req, timeout=25) as response:
        return json.load(response)


def create_dictation_session(formatting_style: str = "formal") -> dict:
    from ..dictation_speechify import mint_client_secret

    return mint_client_secret(formatting_style)
