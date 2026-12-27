"""Pay-per-job gate with real SQLite transactions and no wallet or renderer."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock

import pytest

from vozonda_api import billing, doctor, main, pipeline, settings_store

TEXT = "Local story for a job that should never contact any providers."
AUTH = {"Authorization": "Bearer operator-test", "Idempotency-Key": "one"}


@pytest.fixture
def account(jobs_db, monkeypatch):
    monkeypatch.setattr(billing, "DB_PATH", jobs_db)
    monkeypatch.setenv("VOZONDA_ENABLE_BILLING", "true")
    monkeypatch.setenv("VOZONDA_TOKEN", "operator-test")
    monkeypatch.setenv("VOZONDA_COSTS", '{"piper":{"standard":10,"digest":20,"research":30}}')
    original = settings_store.get_setting
    monkeypatch.setattr(settings_store, "get_setting", lambda k: "piper" if k == "tts.engine" else original(k))
    monkeypatch.setattr(main, "tasks", {})
    monkeypatch.setattr(main, "listeners", {})
    monkeypatch.setattr(main, "_run", AsyncMock())
    billing.init_billing_db()
    billing.create_user("one", 10)
    return billing.create_access_token("one")


def test_write_auth_and_customer_token_are_both_required(api_client, account):
    token, info = account
    payload = {"text": TEXT, "access_token": token}
    assert api_client.post("/jobs", json=payload).status_code == 401
    assert api_client.post("/jobs", json={"text": TEXT}, headers=AUTH).status_code == 401
    billing.revoke_token(info["id"])
    assert api_client.post("/jobs", json=payload, headers=AUTH).status_code == 401
    assert billing.get_user_balance("one") == 10
    main._run.assert_not_called()


@pytest.mark.parametrize("field", ["token", "access_token"])
def test_job_url_credentials_rejected_before_use(api_client, account, field):
    token, _ = account
    for headers, body in [({"Host": "remote.example"}, {"text": TEXT}),
                          (AUTH, {"text": TEXT}), (AUTH, {"text": TEXT, "access_token": token})]:
        response = api_client.post("/jobs", params={field: token}, json=body, headers=headers)
        assert response.status_code == 401 and token not in response.text
    assert billing.list_user_tokens("one")[0]["last_used"] is None
    assert billing.get_user_balance("one") == 10
    assert billing.list_user_charges("one") == []
    main._run.assert_not_called()


@pytest.mark.parametrize("options,amount", [
    ({"text": TEXT}, 10),
    ({"digest": True, "digest_sources": ["text:" + TEXT, "text:another " + TEXT]}, 20),
    ({"text": TEXT, "research_mode": True}, 30),
])
def test_price_before_dispatch_and_atomic_reservation(api_client, account, jobs_db, options, amount):
    token, _ = account
    billing.add_user_balance("one", amount - 11)
    body = {**options, "access_token": token}
    refused = api_client.post("/jobs", json=body, headers=AUTH)
    assert refused.status_code == 402
    assert refused.json()["detail"]["amount_sats"] == amount
    assert refused.headers["cache-control"] == "no-store"
    assert billing.list_user_charges("one") == []
    assert billing.get_user_balance("one") == amount - 1
    with sqlite3.connect(jobs_db) as c:
        for table in ("jobs", "idempotency_keys"):
            assert c.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
    main._run.assert_not_called()
    billing.add_user_balance("one", 1)
    accepted = api_client.post("/jobs", json=body, headers=AUTH)
    assert accepted.status_code == 200 and token not in accepted.text
    job = accepted.json()
    assert job["provider"] == "piper" and job["charge_id"]
    assert billing.get_user_balance("one") == 0
    assert api_client.post("/jobs", json=body, headers=AUTH).json()["id"] == job["id"]
    main._run.assert_called_once_with(job["id"])
    main.store.finish(job["id"])
    assert billing.refund_charge(job["id"]) is None
    main.store.delete(job["id"])
    assert billing.get_user_balance("one") == 0
    assert [x["status"] for x in billing.list_user_charges("one")] == ["confirmed"]


def test_replay_scoped_to_customer_and_checked_after_revocation(api_client, account):
    token, info = account
    billing.create_user("two", 10)
    other = billing.create_access_token("two")[0]

    def post(key):
        return api_client.post("/jobs", json={"text": TEXT, "access_token": key}, headers=AUTH)

    first_id = post(token).json()["id"]
    assert post(other).json()["id"] != first_id
    billing.revoke_token(info["id"])
    assert post(token).status_code == 401
    assert main._run.call_count == 2


@pytest.mark.parametrize("costs", ['{"piper":{"standard":-1}}', '{"piper":{"standard":true}}', '[]', '{'])
def test_invalid_prices_fail_closed(api_client, account, monkeypatch, costs):
    monkeypatch.setenv("VOZONDA_COSTS", costs)
    result = api_client.post("/jobs", json={"text": TEXT, "access_token": account[0]}, headers=AUTH)
    assert result.status_code == 503
    assert billing.get_user_balance("one") == 10
    main._run.assert_not_called()


def test_competing_reservations_and_refunds(account):
    def reserve(i):
        try:
            return billing.charge_job(f"job-{i}", "one", "piper", "standard")["job_id"]
        except billing.InsufficientBalanceError:
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        winners = [job for job in pool.map(reserve, range(8)) if job]
        assert len(winners) == 1 and billing.get_user_balance("one") == 0
        refunds = list(pool.map(billing.refund_charge, winners * 8))
    assert refunds.count(10) == 1 and refunds.count(None) == 7
    assert billing.get_user_balance("one") == 10


def test_concurrent_job_replay_and_interrupted_queue(account):
    def create(i):
        return main.store.create(f"job-{i}", TEXT, user_id="one", access_token_id=account[1]["id"],
                                 provider="piper", idempotency_key="shared")["id"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        ids = set(pool.map(create, range(4)))
    assert len(ids) == 1 and billing.get_user_balance("one") == 0
    main.store.fail_interrupted()
    assert billing.get_user_balance("one") == 10
    assert len(billing.list_user_charges("one")) == 1


@pytest.mark.asyncio
async def test_blocked_pipeline_refunds_only_once(account, monkeypatch):
    monkeypatch.setattr(doctor, "blocking_problem", lambda: "renderer unavailable")
    main.store.create("blocked", TEXT, user_id="one", access_token_id=account[1]["id"], provider="piper")
    updates = [u async for u in pipeline.run_job(main.store, "blocked")]
    assert updates[-1]["state"] == "failed" and "renderer unavailable" in updates[-1]["error"]
    main.store.fail("blocked", "fetch", "late failure")
    assert billing.get_user_balance("one") == 10
    assert [r["status"] for r in billing.list_user_charges("one")] == ["refunded"]


@pytest.mark.parametrize("action", ["cancel", "delete"])
def test_cancel_and_review_deletion_release_pending_balance(account, action):
    main.store.create("waiting", TEXT, user_id="one", access_token_id=account[1]["id"], provider="piper")
    if action == "cancel":
        main.store.update("waiting", state="cancelled")
    else:
        main.store.update("waiting", state="awaiting_review")
        main.store.delete("waiting")
    assert billing.get_user_balance("one") == 10
