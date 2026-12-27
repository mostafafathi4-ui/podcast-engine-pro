"""CAMB cloud TTS seam. Discovery never imports an SDK or performs HTTP."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path

from ..envfile import load_env_file
from ..plugins.types import Permission, PluginKind, PluginMeta
from ..render_camb import BASE, OPENAPI, configured_voice, open_request, option, settings

META = PluginMeta(
    id="camb", kind=PluginKind.TTS_ENGINE, label="camb ai (cloud, model-dependent Persian)",
    permissions=frozenset({Permission.NETWORK, Permission.SUBPROCESS}),
    supports_instructions=False, supports_emotion_instructions=False,
    supports_paralinguistic_tags=False, ui_badge="cloud / multilingual",
    ui_fix_hint="Set CAMB_API_KEY, CAMB_MODEL, CAMB_VOICE, CAMB_LANGUAGE and approved model capabilities in .env.local",
    renderer="render_camb.py", license="CAMB service and voice-specific terms; commercial rights not verified",
    commercial_use=False,
)

# Authenticated catalog metadata verified, NOT a Persian-quality recommendation.
# No native Persian references or exact Rob were returned. Keep auditions out of
# automatic casting until a human approves their speech in the intended language.
SPEAKERS = [
    {"id": "147328", "label": "Zach Mitchell (m, English, audition required)", "native": "English", "default": False},
    {"id": "147339", "label": "Alice Harrison (f, English, audition required)", "native": "English", "default": False},
]


def is_installed() -> bool:
    load_env_file()
    try:
        from ..render_camb import payload

        if not option("API_KEY"):
            return False
        payload("configuration check", configured_voice(), option("MODEL"), "wav", settings(), option("LANGUAGE"))
        return True
    except (ValueError, TypeError, OSError):
        return False


def render_segment(text: str, voice_id: str, out_path: Path, **kwargs) -> Path:
    from ..render_camb import render_segment as render

    load_env_file()
    return render(text, voice_id, out_path, **kwargs)


def catalog(kind: str) -> dict:
    """Read-only catalog. A documented model is not proof of account entitlement."""
    if kind not in ("models", "voices"):
        raise ValueError("CAMB catalog must be models or voices")
    load_env_file()
    if kind == "voices" and not option("API_KEY"):
        raise ValueError("CAMB_API_KEY is required server-side")
    request = urllib.request.Request(OPENAPI if kind == "models" else BASE + "/list-voices",
                                     headers={} if kind == "models" else {"x-api-key": option("API_KEY")})
    try:
        with open_request(request, timeout=25) as response:
            raw = response.read(8 * 1024 * 1024 + 1)
        if len(raw) > 8 * 1024 * 1024:
            raise ValueError("oversized catalog")
        data = json.loads(raw)
        if kind == "models":
            models = data["components"]["schemas"]["SpeechModels"]["enum"]
            return {"models": models, "source": OPENAPI, "access_verified": False}
        voices = data.get("voices") if isinstance(data, dict) else data
        if not isinstance(voices, list):
            raise TypeError("invalid voice catalog")
        # Never expose reference transcripts, private preview URLs or arbitrary fields.
        fields = ("id", "voice_name", "gender", "age", "language", "description", "is_published")
        return {"voices": [{k: v[k] for k in fields if k in v} for v in voices if isinstance(v, dict)],
                "source": BASE + "/list-voices", "access_verified": True}
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"CAMB catalog HTTP {exc.code}") from None
    except (OSError, ValueError, KeyError, TypeError):
        raise RuntimeError("CAMB catalog unavailable or invalid") from None
