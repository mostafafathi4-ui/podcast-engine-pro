"""Read public NIP-51 bookmark lists through the operator's Nostr relays."""

from __future__ import annotations

import asyncio
import json
import re
import secrets
from contextlib import suppress
from typing import Any
from urllib.parse import urlsplit

from .fetcher import FetchError
from .nostr_auth import _bech32_encode, _convert_bits, compute_event_id, normalize_pubkey
from .nostr_profile import _profile_relays
from .nostr_relay import _connect
from .podcast_key import verify_event_signature

PREFIX = "nostr:bookmarks:"
KIND = 10003


def bookmark_author(url: str) -> str | None:
    if not url.startswith(PREFIX):
        return None
    try:
        return normalize_pubkey(url.removeprefix(PREFIX))
    except ValueError:
        raise FetchError("bookmark source requires an npub or hex public key") from None


def _valid(event: Any, author: str) -> bool:
    if not isinstance(event, dict) or event.get("pubkey") != author or event.get("kind") != KIND:
        return False
    stamp, tags, content = event.get("created_at"), event.get("tags"), event.get("content")
    if type(stamp) is not int or stamp < 0 or not isinstance(content, str) or not isinstance(tags, list):
        return False
    if not all(isinstance(tag, list) and all(isinstance(s, str) for s in tag) for tag in tags):
        return False
    if not isinstance(event.get("sig"), str) or len(event["sig"]) != 128:
        return False
    return event.get("id") == compute_event_id(author, stamp, KIND, tags, content) and verify_event_signature(event)


async def _latest(relay: str, author: str) -> dict | None:
    sub = secrets.token_hex(8)
    try:
        async with asyncio.timeout(6):
            ws = await _connect(relay, max_size=256 * 1024, close_timeout=1)
            try:
                await ws.send(json.dumps(["REQ", sub, {"authors": [author], "kinds": [KIND], "limit": 1}]))
                for _ in range(12):
                    frame = json.loads(await ws.recv())
                    if not isinstance(frame, list) or len(frame) < 2 or frame[1] != sub:
                        continue
                    if frame[0] in {"EOSE", "CLOSED"}:
                        break
                    if frame[0] == "EVENT" and len(frame) == 3 and _valid(frame[2], author):
                        return dict(frame[2])
            finally:
                with suppress(Exception):
                    await ws.close()
    except Exception:
        # Another configured relay may have the same replaceable event.
        return None
    return None


def _link(tag: list[str]) -> str:
    if len(tag) < 2:
        return ""
    kind, value = tag[:2]
    if kind == "r" and len(value) <= 4096:
        with suppress(ValueError):
            url = urlsplit(value)
            if url.scheme in {"http", "https"} and url.hostname and url.username is None:
                return value
    if kind == "e" and re.fullmatch("[0-9a-fA-F]{64}", value):
        data = _convert_bits(list(bytes.fromhex(value)), 8, 5, True)
        if data:
            return "https://njump.me/" + _bech32_encode("note", data)
    return ""


async def read_bookmarks(author: str) -> list[dict]:
    relays = list(dict.fromkeys(_profile_relays()))[:5]
    events = await asyncio.gather(*(_latest(relay, author) for relay in relays))
    valid = [event for event in events if event is not None]
    if not valid:
        raise FetchError("no verified public NIP-51 bookmark list available")
    newest = min(valid, key=lambda event: (-event["created_at"], event["id"]))
    links = dict.fromkeys(link for tag in newest["tags"] if (link := _link(tag)))
    # Only public tags, never the encrypted content. The poller guards every link.
    return [{"link": link, "title": ""} for link in list(links)[:20]]
