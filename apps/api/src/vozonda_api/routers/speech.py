"""Authenticated speech catalog and short-lived browser dictation sessions."""

from __future__ import annotations

import urllib.error
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ..providers import speech_service

router = APIRouter(prefix="/speech", tags=["speech"])


async def _require_write_auth(authorization: str | None = Header(None)) -> None:
    from ..main import require_write_auth

    await require_write_auth(authorization)


class DictationSession(BaseModel):
    formatting_style: Literal["formal", "casual", "very_casual"] = "formal"


def _call(provider: str, operation: str, *args):
    try:
        return speech_service(provider, operation, *args)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except urllib.error.HTTPError as exc:
        raise HTTPException(502, f"speech service rejected request: HTTP {exc.code}") from None
    except (OSError, RuntimeError):
        raise HTTPException(502, "speech service unavailable; request was not retried") from None


@router.get("/{provider}/catalog/{kind}", dependencies=[Depends(_require_write_auth)])
def catalog(provider: str, kind: Literal["models", "voices"]):
    return _call(provider, "catalog", kind)


@router.post("/{provider}/dictation-session", dependencies=[Depends(_require_write_auth)])
def dictation_session(provider: str, body: DictationSession) -> JSONResponse:
    return JSONResponse(_call(provider, "create_dictation_session", body.formatting_style),
                        headers={"Cache-Control": "no-store", "Pragma": "no-cache"})
