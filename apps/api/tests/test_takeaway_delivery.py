import asyncio
import json
from unittest.mock import AsyncMock
from xml.etree import ElementTree

import pytest
from fastapi.testclient import TestClient

from vozonda_api import insights, jobs, pipeline, watchlist
from vozonda_api.main import app
from vozonda_api.routers import feeds

FIRST = "آیا کتابخانه مرکزی برای روزهای تعطیل نیز برنامه دارد؟"
SECOND = "ساعت کار کتابخانه در تابستان از صبح تا ظهر است."


@pytest.mark.parametrize("quote", ["", "جمله‌ای که در منبع اصلی نوشته نشده است."])
def test_unsupported_claim_gets_no_borrowed_quote(monkeypatch, quote):
    raw = json.dumps({
        "executive_summary": FIRST, "executive_quote": FIRST,
        "key_takeaways": [{"text": "unsupported", "source_quote": quote}],
    })
    monkeypatch.setattr(insights, "_call_llm", AsyncMock(return_value=raw))
    summary, evidence, points = asyncio.run(insights.extract_insights(f"{FIRST} {SECOND}", language="fa"))
    assert summary == evidence == FIRST
    assert {p["text"] for p in points} == {FIRST, SECOND}


def test_no_cloud_or_backup_dispatch_for_reader(monkeypatch):
    call = AsyncMock()
    monkeypatch.setattr(pipeline, "_chat_completion_once", call)
    monkeypatch.setattr(insights, "llm_chain", lambda: [
        {"name": "custom", "base": "https://example.org/v1"},
        {"name": "local", "base": "http://localhost:1234/v1"},
    ])
    assert asyncio.run(insights.extract_insights(FIRST))[0] == FIRST
    assert asyncio.run(insights.extract_insights(" \n")) == ("", "", [])
    call.assert_not_awaited()


def test_digest_to_watchlist_rss_with_chapter_jump(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "DB_PATH", tmp_path / "digest.db")
    monkeypatch.setattr(feeds, "_feed_is_public", lambda *a, **kw: True)
    monkeypatch.setattr(feeds, "resolve_show_public", lambda n: "1")
    monkeypatch.setattr(feeds, "resolve_show_rss", lambda n: "1")
    monkeypatch.setattr(watchlist, "get_watchlist", lambda wid: {"id": wid, "show_slug": "default"})
    store = jobs.JobStore()
    store.create("other", "https://example.org/other", watchlist_id="other-list")
    store.finish("other")
    store.create("ep", "https://example.org/news", watchlist_id="daily-news", digest=True)
    store.update("ep", description="A & B <daily>", chapters=[
        {"index": 0, "word_offset": 0}, {"index": 1, "word_offset": 4},
    ], script=[{"text": "two words", "t0": time} for time in (0, 5, 12.5)])
    stories = [(FIRST + " ") * 200, SECOND]
    asyncio.run(pipeline._attach_insights(store, "ep", "\n\n".join(stories), digest_bodies=stories))
    pipeline._finalize_insights_timings(store, "ep")
    job = store.finish("ep")
    assert job["factuality_score"] == 1.0
    assert [p["timestamp_ms"] for p in job["key_takeaways"]] == [0, 12500]
    client = TestClient(app)
    result = client.get("/creator/daily-news/feed.xml")
    assert result.status_code == 200
    items = ElementTree.fromstring(result.content).findall("./channel/item")
    assert len(items) == 1
    desc = items[0].findtext("description")
    assert "A & B <daily>" in desc and f"Executive Summary: {FIRST}" in desc
    assert "Key Takeaways:" in desc and SECOND in desc
    assert "source_quote" not in desc
