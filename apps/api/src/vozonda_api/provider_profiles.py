"""Named destinations and credentials. Never copy a profile key to generic settings."""

from __future__ import annotations

import json
import os
import re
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
_disabled: set[str] = set()
_voices: dict[str, str] = {}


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


def selected(kind: str, *, backup: bool = False) -> dict | None:
    """Resolve the entire tuple in one read, even during a concurrent switch."""
    with closing(_conn()) as c:
        if backup:
            row = c.execute("SELECT p.*, m.value AS backup_model FROM managed_profiles p "
                            "JOIN settings s ON s.key='llm.backup_profile_id' AND s.value=p.id "
                            "JOIN settings m ON m.key='llm.backup_model' WHERE p.kind='llm'").fetchone()
            return {**dict(row), 'selected': row['backup_model']} if row and kind == 'llm' else None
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
        backup = c.execute("SELECT m.value FROM settings s JOIN settings m ON m.key='llm.backup_model' "
                           "WHERE s.key='llm.backup_profile_id' AND s.value=?", (pid,)).fetchone()
        if backup and backup[0] not in {m['id'] for m in models}:
            raise ValueError('پیش از حذف این مدل، نویسندهٔ جایگزین را تغییر دهید')
        if model and model not in {m['id'] for m in models}:
            model = models[0]['id'] if models else ''
            if not model and c.execute('SELECT 1 FROM settings WHERE key=? AND value=?', (kind+'.profile_id', pid)).fetchone():
                raise ValueError('برای سرویس فعال حداقل یک مدل لازم است')
        c.execute('INSERT OR REPLACE INTO managed_profiles(id,kind,name,base,key,models,voice,selected) '
                  'VALUES(?,?,?,?,?,?,?,?)', (pid, kind, name, base, key, json.dumps(models), voice, model))
        return _public(c.execute('SELECT * FROM managed_profiles WHERE id=?', (pid,)).fetchone())


def activate(kind: str, pid: str, model: str, *, backup: bool = False) -> None:
    with closing(_conn()) as c, c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute('SELECT * FROM managed_profiles WHERE id=? AND kind=?', (pid, kind)).fetchone()
        if not row:
            raise KeyError(pid)
        if model not in {m['id'] for m in json.loads(row['models'])}:
            raise ValueError('مدل را از فهرست این سرویس انتخاب کنید')
        if backup:
            if kind != 'llm':
                raise ValueError('فقط نویسنده را می‌توان به عنوان جایگزین انتخاب کرد')
            _write(c, **{'llm.backup_profile_id': pid, 'llm.backup_model': model, 'llm.backup_engine': 'custom'})
            return
        c.execute('UPDATE managed_profiles SET selected=? WHERE id=?', (model, pid))
        _write(c, **{kind+'.profile_id': pid, kind+'.engine': 'custom' if kind == 'llm' else 'speech_http'})


def remove(kind: str, pid: str) -> None:
    with closing(_conn()) as c, c:
        if not c.execute('DELETE FROM managed_profiles WHERE id=? AND kind=?', (pid, kind)).rowcount:
            raise KeyError(pid)
        if c.execute("DELETE FROM settings WHERE key='llm.backup_profile_id' AND value=?", (pid,)).rowcount:
            c.execute("DELETE FROM settings WHERE key='llm.backup_model'")
            _write(c, **{'llm.backup_engine': 'none'})
        if c.execute('DELETE FROM settings WHERE key=? AND value=?', (kind+'.profile_id', pid)).rowcount:
            if kind == 'llm':
                c.execute("UPDATE settings SET value='none' WHERE key='llm.engine' AND value='custom'")
            else:
                c.execute("UPDATE settings SET value='piper' WHERE key='tts.engine' AND value='speech_http'")


def _variables(engine: str) -> tuple[str, str, str]:
    prefix = 'VOZONDA_' + engine.upper()
    return ('MISTRAL_API_KEY', '', '') if engine == 'voxtral' else (prefix + '_API_KEY', prefix + '_MODEL', prefix + '_VOICE')


def _apply(engine: str, key: str, model: str, voice: str, disabled: bool) -> None:
    if disabled:
        _disabled.add(engine)
        key = model = voice = ''
    else:
        _disabled.discard(engine)
    _voices[engine] = voice
    # Built-in adapters and their subprocesses read these exact options. Restore
    # the operator's original values on removal, including an unset variable.
    for var, value in zip(_variables(engine), (key, model, voice), strict=True):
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


def disabled_builtin(engine: str) -> bool:
    return engine in _disabled


def panel_voice(engine: str) -> str:
    return _voices.get(engine, '')


def _server_option(var: str) -> str:
    if not var:
        return ''
    return _original.get(var, os.environ.get(var)) or os.environ.get(var.removeprefix('VOZONDA_'), '')


def builtin_status() -> dict:
    with _lock, closing(_conn()) as c:
        rows = {r['id']: dict(r) for r in c.execute("SELECT * FROM managed_profiles WHERE kind='builtin'")}
        result = {}
        for engine in ENGINES:
            row = rows.get(engine, {})
            _, model, voice = _variables(engine)
            result[engine] = {
                'has_key': bool(row.get('key')), 'model': row.get('selected', ''), 'voice': row.get('voice', ''),
                'server_model': _server_option(model), 'server_voice': _server_option(voice) or
                (_server_option(voice + '_FA') if voice else ''), 'disabled': disabled_builtin(engine),
            }
        return result


def set_builtin(engine: str, key: str | None, model: str = '', voice: str = '', *,
                action: str = 'save') -> bool:
    if engine not in ENGINES or not model.isprintable() or action not in {'save', 'disable', 'enable', 'remove', 'clear'}:
        raise ValueError('موتور یا مدل نامعتبر است')
    model, voice = model.strip(), voice.strip()
    if voice and not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,255}', voice):
        raise ValueError('شناسهٔ صدا نامعتبر است')
    if engine == 'voxtral' and (voice or model):
        raise ValueError('این موتور فقط کلید می‌پذیرد')
    with _lock:
        with closing(_conn()) as c, c:
            c.execute('BEGIN IMMEDIATE')
            old = c.execute("SELECT * FROM managed_profiles WHERE kind='builtin' AND id=?", (engine,)).fetchone()
            disabled = disabled_builtin(engine)
            if action in {'disable', 'enable', 'clear'}:
                key, model, voice = (old['key'], old['selected'], old['voice']) if old else ('', '', '')
                if action == 'clear':
                    key = ''
                else:
                    disabled = action == 'disable'
            elif action == 'remove':
                disabled = True
                key = model = voice = ''
            elif key is not None:
                key = _credential(key.strip(), old, '', False)
            else:
                key = model = voice = ''
            if disabled:
                c.execute("UPDATE settings SET value='piper' WHERE key='tts.engine' AND value=?", (engine,))
            if not (key or model or voice or disabled):
                c.execute("DELETE FROM managed_profiles WHERE kind='builtin' AND id=?", (engine,))
            else:
                c.execute("INSERT OR REPLACE INTO managed_profiles(id,kind,key,selected,voice,name) "
                          "VALUES(?,'builtin',?,?,?,?)", (engine, key, model, voice, 'disabled' if disabled else ''))
        _apply(engine, key, model, voice, disabled)
        return bool(old)


def initialize() -> None:
    with _lock, closing(_conn()) as c:
        rows = {r['id']: dict(r) for r in c.execute("SELECT * FROM managed_profiles WHERE kind='builtin'")}
        for engine in ENGINES:
            row = rows.get(engine, {})
            _apply(engine, row.get('key', ''), row.get('selected', ''), row.get('voice', ''), row.get('name') == 'disabled')


initialize()
