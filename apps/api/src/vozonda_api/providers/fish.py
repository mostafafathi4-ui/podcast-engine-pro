"""Discoverable Fish Audio cloud provider; no network or SDK on discovery."""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

from ..plugins.types import Permission, PluginKind, PluginMeta
from ..render_fish import BASE, option

META = PluginMeta(
    id="fish", kind=PluginKind.TTS_ENGINE, label="fish audio (cloud)",
    permissions=frozenset({Permission.NETWORK, Permission.SUBPROCESS}),
    supports_instructions=False, supports_emotion_instructions=False,
    supports_paralinguistic_tags=True, ui_badge="cloud / multilingual",
    ui_fix_hint="Set FISH_API_KEY, FISH_MODEL and FISH_ALLOWED_MODELS in .env.local",
    renderer="render_fish.py", license="Fish Audio service and voice-specific terms",
)

SPEAKERS = [
    {"id": "e29dfaf012b9453c9a8d781f8f6696c3", "label": "Arash (m, Persian)", "native": "Persian"},
    {"id": "9ff6772961574ec299945754e686aaad", "label": "Negar (f, Persian)", "native": "Persian"},
    {"id": "3d6287904102438cb8fcc4a511e5adcf", "label": "Rob (m, English, podcasting)", "native": "English"},
]


def is_installed() -> bool:
    return bool(option("API_KEY") and option("MODEL") and option("MODEL") in option("ALLOWED_MODELS").split(","))


def render_segment(text: str, voice_id: str, out_path: Path, **kwargs) -> Path:
    from ..render_fish import render_segment as render
    return render(text, voice_id, out_path, **kwargs)


def catalog(kind: str) -> dict:
    if kind == "models":
        with urllib.request.urlopen("https://docs.fish.audio/api-reference/openapi.json", timeout=25) as response:
            schema = json.load(response)
        models = next(p["schema"]["enum"] for p in schema["paths"]["/v1/tts"]["post"]["parameters"] if p["name"] == "model")
        return {"models": models, "source": "official OpenAPI", "access_verified": False}
    if kind != "voices":
        raise ValueError("Fish catalog must be models or voices")
    if not option("API_KEY"):
        raise ValueError("FISH_API_KEY is required")
    request = urllib.request.Request(BASE + "/model?language=fa&sort_by=score&page_size=20",
                                    headers={"Authorization": "Bearer " + option("API_KEY")})
    with urllib.request.urlopen(request, timeout=25) as response:
        return json.load(response)


def create_dictation_session(formatting_style: str = "formal") -> dict:
    from ..dictation_fish import mint_client_token
    if formatting_style != "formal":
        raise ValueError("Fish ASR has no Speechify formatting-style presets")
    return mint_client_token()
