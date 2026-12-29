"""A job is linked to its numbered show, so the show's Nostr opt-in can be found.

Shows live in settings as show.<n>.* (exposed as slug 's<n>'); a job only carries the
show NAME. NOSTR-1 stored a slug derived from the name ('My Show' -> 'my-show'), which
never matches show.<n>.nostr, so an opted-in show would never publish (2026-10-02)."""
import pytest
from fastapi.testclient import TestClient

from vozonda_api.jobs import init_db
from vozonda_api.main import _show_index_for, app


@pytest.fixture
def client(tmp_path, monkeypatch):
    import vozonda_api.jobs as jobs_mod
    import vozonda_api.settings_store as settings_mod

    monkeypatch.setattr(jobs_mod, "DB_PATH", tmp_path / "jobs.db")
    init_db()
    monkeypatch.delenv("VOZONDA_TOKEN", raising=False)
    monkeypatch.delenv("VOZONDA_ENABLE_BILLING", raising=False)

    # Shows live in the worker-wide settings DB, so an earlier test in the same
    # worker would shift the numbering this test asserts on. Snapshot it and
    # start from no numbered show.
    with settings_mod._conn() as c:
        kept = c.execute("SELECT key, value FROM settings WHERE key LIKE 'show.%'").fetchall()
        c.execute("DELETE FROM settings WHERE key LIKE 'show.%'")
        c.commit()

    async def fake_run(job_id, runner=None):
        pass

    monkeypatch.setattr("vozonda_api.main._run", fake_run)
    yield TestClient(app)

    with settings_mod._conn() as c:
        c.execute("DELETE FROM settings WHERE key LIKE 'show.%'")
        c.executemany("INSERT INTO settings (key, value) VALUES (?, ?)", [tuple(r) for r in kept])
        c.commit()


def _job(client, show_name):
    body = {"text": "An article text that is clearly longer than twenty characters for the job.", "show_name": show_name}
    res = client.post("/jobs", json=body)
    assert res.status_code == 200, res.text
    return client.get(f"/jobs/{res.json()['id']}").json()


def test_job_links_to_the_numbered_show_by_its_exact_name(client):
    first = client.post("/shows", json={"name": "Morning Brief"}).json()["slug"]
    second = client.post("/shows", json={"name": "My Show"}).json()["slug"]
    assert first != second
    num = second.lstrip("s")
    job = _job(client, "My Show")
    assert job["show_slug"] == num, "must match the settings key show.<n>.nostr"
    assert _show_index_for("  my show ") == num


def test_job_still_links_when_an_earlier_show_number_was_deleted(client):
    """A gap in the numbering must not hide the later show: its jobs would
    lose the Nostr opt-in stored under show.<n>.nostr."""
    first = client.post("/shows", json={"name": "Morning Brief"}).json()["slug"]
    second = client.post("/shows", json={"name": "My Show"}).json()["slug"]
    num = second.lstrip("s")
    assert client.delete(f"/shows/{first}").json() == {"deleted": first}
    assert _show_index_for("Morning Brief") is None
    assert _job(client, "My Show")["show_slug"] == num


def test_unknown_or_missing_show_name_links_to_nothing(client):
    client.post("/shows", json={"name": "My Show"})
    assert _job(client, "Other Show")["show_slug"] == ""
    assert _show_index_for(None) is None and _show_index_for("") is None
