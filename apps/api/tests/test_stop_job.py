"""Stopping active work and deleting a stored episode are different actions."""

import pytest
from fastapi.testclient import TestClient

from vozonda_api import jobs, main


@pytest.mark.parametrize("state", ["queued", "running", "done", "failed", "awaiting_review"])
def test_stop_preserves_job_and_media(tmp_path, monkeypatch, state):
    monkeypatch.setattr(jobs, "DB_PATH", tmp_path / "jobs.db")
    monkeypatch.setattr(main, "MEDIA_DIR", tmp_path)
    store = jobs.JobStore()
    monkeypatch.setattr(main, "store", store)
    store.create("episode", "https://example.org/story")
    store.update("episode", state=state, title="قسمت آزمایشی")
    media = tmp_path / "episode.txt"
    media.write_text("persist")
    expected = "cancelled" if state in {"queued", "running"} else state
    client = TestClient(main.app)
    for _ in range(2):
        response = client.post("/jobs/episode/cancel")
        assert response.status_code == 200
        assert response.json()["id"] == "episode"
        assert response.json()["state"] == expected
        assert store.get("episode")["state"] == expected
        assert media.read_text() == "persist"
    assert client.post("/jobs/missing/cancel").status_code == 404
