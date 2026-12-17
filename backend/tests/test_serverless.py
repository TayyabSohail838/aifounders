"""Serverless mode (Vercel): nothing runs in the background; each stage runs
inside a POST /advance request, guarded by a lease in the database."""

import time

import pytest
from fastapi.testclient import TestClient

from app import store
from app.config import settings
from app.main import app

WS = {"X-Workspace": "serverless-ws-1"}


@pytest.fixture
def serverless():
    object.__setattr__(settings, "serverless", True)
    yield
    object.__setattr__(settings, "serverless", False)


def test_stages_run_only_when_advanced(serverless):
    with TestClient(app) as client:
        assert client.get("/api/health").json()["serverless"] is True
        r = client.post("/api/runs", json={"idea": "Shared cold storage for small fruit farmers near Multan",
                                           "market": "Pakistan"}, headers=WS)
        run_id = r.json()["run"]["id"]

        # Nothing happens in the background.
        time.sleep(0.3)
        data = client.get(f"/api/runs/{run_id}").json()
        assert data["run"]["status"] == "framing" and not data["busy"]

        # Someone else can't drive it.
        assert client.post(f"/api/runs/{run_id}/advance",
                           headers={"X-Workspace": "intruder-0000"}).status_code == 403

        data = client.post(f"/api/runs/{run_id}/advance", headers=WS).json()
        assert data["run"]["status"] == "awaiting_assumptions" and not data["busy"]

        # Advancing at a checkpoint is a no-op.
        assert client.post(f"/api/runs/{run_id}/advance", headers=WS).json()["run"]["status"] == "awaiting_assumptions"

        a = data["run"]["assumptions"]
        client.post(f"/api/runs/{run_id}/assumptions", headers=WS, json={
            "assumptions": [{"id": x["id"], "statement": x["statement"]} for x in a],
            "prediction": {"confidence": 60, "expected_verdict": "TEST FIRST"}})
        assert client.get(f"/api/runs/{run_id}").json()["run"]["status"] == "researching"

        data = client.post(f"/api/runs/{run_id}/advance", headers=WS).json()
        assert data["run"]["status"] == "awaiting_review", data["run"]["error"]
        assert data["run"]["evidence"] and data["run"]["personas"]

        client.post(f"/api/runs/{run_id}/review", headers=WS, json={})
        data = client.post(f"/api/runs/{run_id}/advance", headers=WS).json()
        assert data["run"]["status"] == "awaiting_decision" and data["run"]["verdict"]


def test_lease_blocks_a_second_worker(serverless):
    with TestClient(app) as client:
        r = client.post("/api/runs", json={"idea": "Weekend coding clubs for kids run in mosques",
                                           "market": "Lahore"}, headers=WS)
        run_id = r.json()["run"]["id"]

        assert store.claim(run_id, 60)          # another request is working on it
        assert not store.claim(run_id, 60)
        assert client.get(f"/api/runs/{run_id}").json()["busy"]
        data = client.post(f"/api/runs/{run_id}/advance", headers=WS).json()
        assert data["run"]["status"] == "framing"  # left alone, not run twice

        store.release(run_id)
        assert store.claim(run_id, -1)          # a lease that already expired...
        assert store.claim(run_id, 60)          # ...can be taken over
        store.release(run_id)
        data = client.post(f"/api/runs/{run_id}/advance", headers=WS).json()
        assert data["run"]["status"] == "awaiting_assumptions"
