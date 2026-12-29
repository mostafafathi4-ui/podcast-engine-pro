"""Settings panel for writer and speech profiles. Credentials are write-only."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError

from .. import provider_profiles as store
from ..providers.script import catalog_request, script_call

router = APIRouter(prefix='/managed', tags=['managed providers'])
Kind = Literal['llm', 'tts']


class Model(BaseModel):
    id: str
    name: str = ''


class Profile(BaseModel):
    name: str = Field(max_length=60)
    base: str
    voice: str = Field(default='', max_length=256)
    models: list[Model] = Field(default_factory=list, max_length=2048)
    key: str = ''
    clear_key: bool = False


class Builtin(BaseModel):
    key: str
    model: str = Field(default='', max_length=256)
    voice: str = Field(default='', max_length=256)
    action: Literal['save', 'disable', 'enable', 'remove', 'clear'] = 'save'


@contextmanager
def errors() -> Iterator[None]:
    try:
        yield
    except KeyError:
        raise HTTPException(404, 'سرویس پیدا نشد') from None
    except ValidationError:
        # FastAPI validation responses can include raw input (including a key).
        raise HTTPException(422, 'اطلاعات سرویس نامعتبر است') from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


async def payload(request: Request) -> dict:
    if request.headers.get('content-type', '').split(';')[0] != 'application/json':
        raise HTTPException(415, 'JSON required')
    try:
        data = await request.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise HTTPException(422, 'Invalid JSON')
    return data


@router.get('/builtin')
def builtin_status() -> dict:
    return store.builtin_status()


@router.put('/builtin/{engine}')
async def put_builtin(engine: str, request: Request) -> dict:
    with errors():
        body = Builtin.model_validate(await payload(request))
        store.set_builtin(engine, body.key, body.model, body.voice, action=body.action)
    return store.builtin_status()[engine]


@router.delete('/builtin/{engine}')
def delete_builtin(engine: str) -> dict:
    with errors():
        removed = store.set_builtin(engine, None)
    return {'removed': removed}


@router.get('/{kind}')
def listing(kind: Kind) -> dict:
    return {'profiles': store.profiles(kind)}


@router.post('/{kind}', status_code=201)
@router.put('/{kind}/{pid}')
async def save(kind: Kind, request: Request, pid: str | None = None) -> dict:
    with errors():
        data = Profile.model_validate(await payload(request))
        result = store.save(kind, pid if request.method == 'PUT' else None, data.model_dump())
    return result


@router.delete('/{kind}/{pid}')
def remove(kind: Kind, pid: str) -> dict:
    with errors():
        store.remove(kind, pid)
    return {'deleted': pid}


@router.post('/{kind}/{pid}/select')
def select(kind: Kind, pid: str, body: Model, backup: bool = False) -> dict:
    with errors():
        store.activate(kind, pid, body.id, backup=backup)
    return {'selected': pid}


@router.post('/llm/{pid}/probe')
async def probe(pid: str) -> dict:
    profile = store.get_llm_profile(pid)
    if profile is None:
        raise HTTPException(404, 'unknown profile')
    key = profile['key']
    url, headers = catalog_request(profile['base'], key)
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
            response = await client.get(url, headers=headers)
        if response.status_code != 200:
            return {'status': 'error', 'error': f'HTTP {response.status_code}'}
        models = [{'id': m['id'], 'name': m.get('name') or m.get('display_name') or m['id']}
                  for m in response.json()['data'] if isinstance(m, dict) and isinstance(m.get('id'), str)]
        models = [Model.model_validate(m).model_dump() for m in models]
        safe = [m for m in models if not key or all(key not in field for field in m.values())]
        return {'status': 'ok', 'models': store.clean_models(safe), 'generation_verified': False}
    except (OSError, httpx.HTTPError, ValueError, TypeError, KeyError):
        return {'status': 'error', 'error': 'فهرست مدل‌ها در دسترس نیست'}


@router.post('/llm/{pid}/trial')
async def trial(pid: str, body: Model) -> dict:
    """One explicit, bounded writer call. Never echo remote content or error bodies."""
    import json

    profile = store.get_llm_profile(pid)
    if profile is None:
        raise HTTPException(404, 'unknown profile')
    if body.id not in {m['id'] for m in json.loads(profile['models'])}:
        raise HTTPException(422, 'مدل را از فهرست این سرویس انتخاب کنید')
    try:
        lines, _ = await script_call(
            prompt='Return only a JSON array with one object: speaker is A, text is a short original greeting in Persian about rain. No markdown.',
            base=profile['base'], key=profile['key'], model=body.id, max_tokens=160, timeout=25,
        )
        if lines and isinstance(lines[0], dict) and isinstance(lines[0].get('text'), str) and lines[0]['text'].strip():
            return {'status': 'ok'}
    except httpx.HTTPStatusError as exc:
        return {'status': 'error', 'error': f'HTTP {exc.response.status_code}'}
    except (OSError, httpx.HTTPError):
        return {'status': 'unknown'}
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        pass
    return {'status': 'error', 'error': 'پاسخ، متن قابل استفاده برای قسمت نداشت'}
