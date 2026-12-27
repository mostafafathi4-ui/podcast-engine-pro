import asyncio
import json
from unittest.mock import AsyncMock

import pytest
from coincurve import PrivateKey

from vozonda_api import jobs, main, nostr_auth, watchlist, watchlist_poller
from vozonda_api import nostr_bookmarks as bookmarks
from vozonda_api.fetcher import FetchError


def signed(key, stamp, tags):
    author = key.public_key.format(compressed=True)[1:].hex()
    content = "private payload"
    eid = nostr_auth.compute_event_id(author, stamp, 10003, tags, content)
    return {"pubkey": author, "kind": 10003, "created_at": stamp, "tags": tags, "content": content,
            "id": eid, "sig": key.sign_schnorr(bytes.fromhex(eid)).hex()}


def test_newest_signed_list_and_public_tags_only(monkeypatch):
    key = PrivateKey()
    link = ["r", "https://example.org/story"]
    latest = signed(key, 34, [link, link, ["r", "file:///x"], ["e", "12" * 32]])
    author = latest["pubkey"]
    events = {"old": signed(key, 10, [["r", "https://example.org/old"]]), "new": latest,
              "changed": {**latest, "created_at": 99}, "other": signed(PrivateKey(), 101, [link])}
    closed = []

    class Relay:
        def __init__(self, name):
            self.name = name
            self.frames = []

        async def send(self, raw):
            op, sub, query = json.loads(raw)
            assert op == "REQ" and query == {"authors": [author], "kinds": [10003], "limit": 1}
            self.frames = [["EVENT", sub, events[self.name]], ["EOSE", sub]]

        async def recv(self):
            return json.dumps(self.frames.pop(0))

        async def close(self):
            closed.append(self.name)

    async def connect(name, **kw):
        return Relay(name)

    monkeypatch.setattr(bookmarks, "_connect", connect)
    monkeypatch.setattr(bookmarks, "_profile_relays", lambda: list(events))
    entries = asyncio.run(watchlist_poller._entries(bookmarks.PREFIX + nostr_auth.hex_to_npub(author)))
    assert len(entries) == 2 and entries[0]["link"] == link[1]
    assert entries[1]["link"].startswith("https://njump.me/note1")
    assert "private payload" not in str(entries)
    assert sorted(closed) == sorted(events)
    monkeypatch.setattr(bookmarks, "_profile_relays", lambda: ["changed", "other"])
    with pytest.raises(FetchError, match="no verified"):
        asyncio.run(bookmarks.read_bookmarks(author))


def test_watchlist_api_normalizes_and_rejects_invalid(jobs_db, api_client, monkeypatch):
    author = "ab" * 32
    monkeypatch.setattr(watchlist_poller, "poll_single", AsyncMock(return_value=[]))
    source = bookmarks.PREFIX + nostr_auth.hex_to_npub(author)
    response = api_client.post("/watchlist", json={"feed_url": source})
    assert response.status_code in (200, 201)
    assert response.json()["feed_url"] == bookmarks.PREFIX + author
    assert api_client.post("/watchlist", json={"feed_url": bookmarks.PREFIX + author}).status_code == 409
    assert api_client.post("/watchlist", json={"feed_url": source + "?relay=x"}).status_code == 422


def test_poll_uses_existing_guard_and_job_dedup(jobs_db, monkeypatch):
    source = bookmarks.PREFIX + "ab" * 32
    wl = watchlist.create_watchlist(source, "balanced", "dialog", "auto", 2)
    link = "https://example.org/new"
    seen = []

    def guard(url):
        seen.append(url)
        if url != link:
            raise FetchError("blocked")

    monkeypatch.setattr(watchlist_poller, "guard_url", guard)
    monkeypatch.setattr(bookmarks, "read_bookmarks", AsyncMock(return_value=[
        {"link": "http://127.0.0.1"}, {"link": link}, {"link": link},
    ]))
    monkeypatch.setattr(main, "_run", AsyncMock())
    store = jobs.JobStore()
    created = asyncio.run(watchlist_poller.poll_single(wl, store, {}, {}, is_manual=True))
    assert len(created) == 1 and store.get(created[0])["url"] == link
    assert seen == ["http://127.0.0.1", link]
    assert asyncio.run(watchlist_poller.poll_single(wl, store, {}, {}, is_manual=True)) == []
