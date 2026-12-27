"""Runtime regressions discovered while checking the full API type boundary."""

from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from vozonda_api import jobs, main, pipeline


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "DB_PATH", tmp_path / "jobs.db")
    jobs.init_db()
    return jobs.JobStore()


def test_job_update_persists_charge_identifier(store):
    store.create("charged", "https://example.com/article")
    assert store.get("charged")["charge_id"] is None
    store.update("charged", charge_id="charge-123")
    store.update("charged", description="later update")
    assert store.get("charged")["charge_id"] == "charge-123"


@pytest.mark.asyncio
async def test_binary_audio_is_not_parsed_as_html(monkeypatch):
    monkeypatch.setattr(pipeline, "fetch_article", AsyncMock(return_value=b"audio bytes"))
    with pytest.raises(pipeline.FetchError, match="audio source for transcription"):
        await pipeline._extract("https://example.com/audio.mp3")


@pytest.mark.asyncio
async def test_research_uses_resolved_chain_and_existing_extractor(store, monkeypatch):
    seed = "https://example.com/seed"
    linked = "https://example.com/linked"
    store.create("research", seed)
    chain = [{"name": "mock", "model": "configured-model"}]
    monkeypatch.setattr(pipeline, "fetch_article", AsyncMock(return_value="seed HTML"))
    monkeypatch.setattr(pipeline, "_discover_links", lambda html, url: [linked])
    monkeypatch.setattr(pipeline, "llm_chain", lambda: chain)
    triage = AsyncMock(return_value=[linked])
    monkeypatch.setattr(pipeline, "_triage_links", triage)
    monkeypatch.setattr(pipeline, "_sub_fetch", AsyncMock(return_value=[{"url": linked, "body": "linked HTML"}]))
    extractor = AsyncMock(return_value=("Linked title", "body", None))
    monkeypatch.setattr(pipeline, "_extract", extractor)
    stream = pipeline._run_research_job(store, "research", store.get("research"))
    try:
        async for update in stream:
            if update["current_stage"] == "script":
                break
    finally:
        await stream.aclose()
    triage.assert_awaited_once_with(seed, [linked], chain, max_results=3)
    extractor.assert_awaited_once_with(linked, html="linked HTML")
    assert store.get("research")["research_sources"] == [seed, linked]


def test_watchlist_cover_rejects_text_form_field(store, monkeypatch):
    from vozonda_api import watchlist

    monkeypatch.setattr(watchlist, "get_watchlist", lambda wid: {"id": wid})
    monkeypatch.delenv("VOZONDA_TOKEN", raising=False)
    response = TestClient(main.app).post("/watchlist/example/cover", data={"file": "not an uploaded file"})
    assert response.status_code == 422
    assert response.json()["detail"] == "missing file"
