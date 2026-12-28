"""Named destinations and credentials. Never copy a profile key to generic settings."""

from __future__ import annotations

import json
import os
import secrets
import sqlite3
import threading
from contextlib import closing
from urllib.parse import urlsplit

from .settings_store import SECRET_MASK as MASK
from .settings_store import _conn

ENGINES = ('elevenlabs', 'speechify', 'fish', 'tts_ai', 'camb', 'voxtral')
_original: dict[str, str | None] = {}
_lock = threading.Lock()


def _write(c: sqlite3.Connection, **values: str) -> None:
    c.executemany('INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)', values.items())


def _public(row: sqlite3.Row) -> dict:
    return {'id':row['id'], 'name':row['name'], 'base':row['base'], 'kind':row['kind'],
            'key':MASK if row['key'] else '', 'has_key':bool(row['key']),
            'models':json.loads(row['models']), 'voice':row['voice'], 'selected':row['selected']}


def profiles(kind: str) -> list[dict]:
    with closing(_conn()) as c:
        return [_public(r) for r in c.execute('SELECT * FROM managed_profiles WHERE kind=? ORDER BY name', (kind,))]


def get_llm_profile(profile_id: str) -> dict | None:
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM managed_profiles WHERE kind='llm' AND id=?", (profile_id,)).fetchone()
        return dict(row) if row else None


def selected(kind: str) -> dict | None:
    """Resolve the entire tuple in one read, even during a concurrent switch."""
    with closing(_conn()) as c:
        row = c.execute('SELECT p.* FROM settings s JOIN managed_profiles p ON s.value=p.id '
                        'WHERE s.key=? AND p.kind=?', (kind + '.profile_id', kind)).fetchone()
        return dict(row) if row else None


def _base(value: str) -> str:
    value = value.strip().rstrip('/')
    try:
        url = urlsplit(value)
        valid = (url.hostname and url.username is None and url.port != 0 and not url.query and not url.fragment
                 and (url.scheme == 'https' or url.scheme == 'http' and url.hostname in {'localhost', '127.0.0.1', '::1'}))
    except ValueError:
        valid = False
    if not valid or len(value) > 400 or '\\' in value or any(ord(x) <= 32 for x in value):
        raise ValueError('نشانی HTTPS یا HTTP محلی، بدون نام کاربری، رمز و پارامتر لازم است')
    return value


def _credential(value: str, old: sqlite3.Row | None, base: str, clear: bool) -> str:
    if clear:
        return ''
    if value in ('', MASK):
        if old and old['key'] and old['base'] != base:
            raise ValueError('برای تغییر نشانی، کلید جدید وارد کنید یا حذف کلید را بزنید')
        return old['key'] if old else ''
    if len(value) > 2048 or not value.isascii() or not value.isprintable():
        raise ValueError('کلید نامعتبر است')
    return value


def clean_models(items: list[dict]) -> list[dict]:
    models = {}
    for item in items:
        mid = item['id'].strip().strip('\u200b\u200c\u200d\ufeff').strip()
        if not mid or len(mid) > 256 or not mid.isprintable():
            raise ValueError('شناسهٔ مدل نامعتبر است')
        models[mid] = {'id': mid, 'name': (item.get('name') or mid)[:256]}
    return list(models.values())


def save(kind: str, pid: str | None, data: dict) -> dict:
    name = data['name'].strip()
    if not name:
        raise ValueError('نام سرویس لازم است')
    base = _base(data['base'])
    models = clean_models(data['models'])
    voice = data['voice'].strip()
    if kind == 'tts' and (not voice or not models):
        raise ValueError('مدل و شناسهٔ صدا لازم است')
    with closing(_conn()) as c, c:
        c.execute('BEGIN IMMEDIATE')
        old = c.execute('SELECT * FROM managed_profiles WHERE id=? AND kind=?', (pid, kind)).fetchone()
        if pid and not old:
            raise KeyError(pid)
        key = _credential(data['key'].strip(), old, base, data['clear_key'])
        pid = pid or secrets.token_hex(12)
        model = old['selected'] if old else ''
        if model and model not in {m['id'] for m in models}:
            model = models[0]['id'] if models else ''
            if not model and c.execute('SELECT 1 FROM settings WHERE key=? AND value=?', (kind+'.profile_id', pid)).fetchone():
                raise ValueError('برای سرویس فعال حداقل یک مدل لازم است')
        c.execute('INSERT OR REPLACE INTO managed_profiles(id,kind,name,base,key,models,voice,selected) '
                  'VALUES(?,?,?,?,?,?,?,?)', (pid, kind, name, base, key, json.dumps(models), voice, model))
        return _public(c.execute('SELECT * FROM managed_profiles WHERE id=?', (pid,)).fetchone())


def activate(kind: str, pid: str, model: str) -> None:
    with closing(_conn()) as c, c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute('SELECT * FROM managed_profiles WHERE id=? AND kind=?', (pid, kind)).fetchone()
        if not row:
            raise KeyError(pid)
        if model not in {m['id'] for m in json.loads(row['models'])}:
            raise ValueError('مدل را از فهرست این سرویس انتخاب کنید')
        c.execute('UPDATE managed_profiles SET selected=? WHERE id=?', (model, pid))
        _write(c, **{kind+'.profile_id': pid, kind+'.engine': 'custom' if kind == 'llm' else 'speech_http'})


def remove(kind: str, pid: str) -> None:
    with closing(_conn()) as c, c:
        if not c.execute('DELETE FROM managed_profiles WHERE id=? AND kind=?', (pid, kind)).rowcount:
            raise KeyError(pid)
        if c.execute('DELETE FROM settings WHERE key=? AND value=?', (kind+'.profile_id', pid)).rowcount:
            if kind == 'llm':
                c.execute("UPDATE settings SET value='none' WHERE key IN ('llm.engine','llm.backup_engine') AND value='custom'")
            else:
                c.execute("UPDATE settings SET value='piper' WHERE key='tts.engine' AND value='speech_http'")


def _variables(engine: str) -> tuple[str, str]:
    prefix = 'VOZONDA_' + engine.upper()
    return ('MISTRAL_API_KEY', '') if engine == 'voxtral' else (prefix + '_API_KEY', prefix + '_MODEL')


def _apply(engine: str, key: str, model: str) -> None:
    # Built-in adapters and their subprocesses read these exact options. Restore
    # the operator's original values on removal, including an unset variable.
    for var, value in zip(_variables(engine), (key, model), strict=True):
        if not var:
            continue
        if value:
            _original.setdefault(var, os.environ.get(var))
            os.environ[var] = value
        elif var in _original:
            original = _original.pop(var)
            if original is None:
                os.environ.pop(var, None)
            else:
                os.environ[var] = original


def builtin_status() -> dict:
    with closing(_conn()) as c:
        rows = {r['id']: r for r in c.execute("SELECT * FROM managed_profiles WHERE kind='builtin'")}
    return {e: {'has_key': e in rows, 'model': rows[e]['selected'] if e in rows else ''} for e in ENGINES}


def set_builtin(engine: str, key: str | None, model: str = '') -> bool:
    if engine not in ENGINES or '\0' in model:
        raise ValueError('موتور یا مدل نامعتبر است')
    with _lock:
        with closing(_conn()) as c, c:
            old = c.execute("SELECT * FROM managed_profiles WHERE kind='builtin' AND id=?", (engine,)).fetchone()
            if key is None:
                c.execute("DELETE FROM managed_profiles WHERE kind='builtin' AND id=?", (engine,))
            else:
                key = _credential(key.strip(), old, '', False)
                if not key:
                    raise ValueError('کلید را وارد کنید')
                c.execute("INSERT OR REPLACE INTO managed_profiles(id,kind,key,selected) VALUES(?,'builtin',?,?)",
                          (engine, key, model.strip()))
        _apply(engine, key or '', model.strip())
        return bool(old)


def initialize() -> None:
    with closing(_conn()) as c, c:
        for row in c.execute("SELECT * FROM managed_profiles WHERE kind='builtin'"):
            if row['id'] in ENGINES:
                _apply(row['id'], row['key'], row['selected'])


initialize()
