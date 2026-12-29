"""'auto' language reaches the voice stage as the detected source language.

Before 2026-09-23 a German article with language=auto got a German script
(the script stage used the detected language) but English default voices
and language "English" in the renderer config.
"""

import asyncio
import json

import pytest

from vozonda_api import pipeline
from vozonda_api.jobs import JobStore
from vozonda_api.voices import DEFAULT_TIMBRE_FOR


class _Stop(Exception):
    pass


def _render_cfg(tmp_path, monkeypatch, language, source_lang):
    import vozonda_api.jobs as jobs_mod

    monkeypatch.setattr(jobs_mod, "DB_PATH", tmp_path / "jobs.db")
    # pin the engine: other tests may leave a different tts.engine behind
    monkeypatch.setattr("vozonda_api.settings_store.get_setting", lambda k: "qwen_tts" if k == "tts.engine" else None)
    store = JobStore()
    store.create("j-lang", "https://de.example.org/artikel", language=language)
    if source_lang:
        store.add_stage_meta("j-lang", "extract", source_lang=source_lang)

    async def no_render(*a, **k):  # the config is written before the renderer starts
        raise _Stop

    monkeypatch.setattr(pipeline.asyncio, "create_subprocess_exec", no_render)
    lines = [{"speaker": "A", "text": "Hallo."}, {"speaker": "B", "text": "Servus."}]
    with pytest.raises(_Stop):
        asyncio.run(pipeline._voice_local(store, "j-lang", lines, tmp_path, fmt="dialog", language=language))
    return json.loads((tmp_path / "j-lang.voice.json").read_text())


def test_auto_uses_the_detected_source_language(tmp_path, monkeypatch):
    cfg = _render_cfg(tmp_path, monkeypatch, "auto", "de")
    assert cfg["language"] == "German"
    assert cfg["voices"]["A"]["timbre"] == DEFAULT_TIMBRE_FOR["de"]["a"]


def test_explicit_language_wins_over_detection(tmp_path, monkeypatch):
    cfg = _render_cfg(tmp_path, monkeypatch, "en", "de")
    assert cfg["language"] == "English"


def test_auto_without_detection_stays_english(tmp_path, monkeypatch):
    cfg = _render_cfg(tmp_path, monkeypatch, "auto", None)
    assert cfg["language"] == "English"


def test_farsi_detection():
    assert pipeline.detect_source_lang('سلام دنیا') == 'fa'
    assert pipeline.detect_source_lang('این یک برنامه برای یادگیری Python است.') == 'fa'
    assert pipeline.detect_source_lang('this is a test of the voice in the application ' * 8 + 'سلام') == 'en'
    assert pipeline.detect_source_lang('هذا النص باللغة العربية فقط') is None


@pytest.mark.parametrize('engine', ['fish','speechify','elevenlabs'])
@pytest.mark.parametrize('count', [1,2,3])
def test_cast_and_script_language(tmp_path, monkeypatch, engine, count):
    monkeypatch.setattr('vozonda_api.jobs.DB_PATH', tmp_path/'cast.db')
    monkeypatch.setattr('vozonda_api.settings_store.get_setting', lambda k: engine if k == 'tts.engine' else None)
    store = JobStore()
    voice = {f'{s}.timbre':s for s in ('solo','a','b','c')}
    fmt = 'narration' if count == 1 else 'dialog'
    store.create('cast', 'test', fmt=fmt, hosts=max(count,2), voice={**voice, 'count':2})
    job = store.get('cast')
    assert job['hosts'] == job['voice_profile']['count'] == count

    async def capture(engine, path, **kwargs):
        return json.loads(path.read_text(encoding='utf8'))

    monkeypatch.setattr(pipeline,'render_tts_config',capture)
    lines = [{'speaker':s,'text':'این یک متن فارسی است.'} for s in 'ABC']
    cfg = asyncio.run(pipeline._voice_local(store, 'cast', lines, tmp_path, fmt=fmt))
    assert cfg['language'] == 'Persian'
    assert len({v['timbre'] for v in cfg['voices'].values()}) == count


@pytest.mark.parametrize('detail,reason', [('HTTP 401','کلید'),('HTTP 402','اعتبار'),('HTTP 403','مجوز'),
    ('HTTP 429','محدودیت'),('HTTP 400 prosody.speed','سرعت'),('HTTP 503','UNKNOWN'),('outcome UNKNOWN','UNKNOWN')])
def test_voice_error(detail, reason):
    error = pipeline._voice_failure('fish', detail + ' private-data', 1)
    assert reason in str(error) and 'private-data' not in str(error)
    assert isinstance(error, pipeline.SpeechOutcomeUnknown) == (reason == 'UNKNOWN')
