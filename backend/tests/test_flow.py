"""End-to-end through the HTTP API with the offline model stub."""

import time

from fastapi.testclient import TestClient

from app.main import app

WS = {"X-Workspace": "test-workspace-1"}
OTHER = {"X-Workspace": "someone-else-99"}


def wait_for(client, run_id, status, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = client.get(f"/api/runs/{run_id}").json()
        if data["run"]["status"] == status and not data["busy"]:
            return data
        assert data["run"]["status"] != "error", data["run"]["error"]
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {status}, at {data['run']['status']}")


def test_full_validation_run():
    with TestClient(app) as client:
        assert client.get("/api/health").json()["ready"]

        r = client.post("/api/runs", json={"idea": "A marketplace for freelance bookkeepers and small shops",
                                           "market": "Pakistan"}, headers=WS)
        assert r.status_code == 200, r.text
        run_id = r.json()["run"]["id"]

        data = wait_for(client, run_id, "awaiting_assumptions")
        assumptions = data["run"]["assumptions"]
        assert len(assumptions) == 5

        # Checkpoint 1: someone else can't touch it; the founder edits, adds and predicts.
        payload = {"assumptions": [{"id": a["id"], "statement": a["statement"], "category": a["category"],
                                    "risk": a["risk"]} for a in assumptions],
                   "prediction": {"confidence": 70, "expected_verdict": "GO", "note": "gut feel"}}
        payload["assumptions"][0]["statement"] = "Shop owners spend more than 4 hours a week on books"
        payload["assumptions"].append({"statement": "Owners find bookkeepers through word of mouth today",
                                       "category": "market", "risk": "medium"})
        assert client.post(f"/api/runs/{run_id}/assumptions", json=payload, headers=OTHER).status_code == 403
        assert client.post(f"/api/runs/{run_id}/assumptions", json=payload, headers=WS).status_code == 200

        data = wait_for(client, run_id, "awaiting_review")
        run = data["run"]
        origins = [a["origin"] for a in run["assumptions"]]
        assert origins[0] == "edited" and origins[-1] == "founder"
        assert run["evidence"], "evidence should be extracted"
        # Invented quotes are caught by code, real ones verified.
        assert any(e["quote_verified"] for e in run["evidence"])
        assert any(not e["quote_verified"] for e in run["evidence"])
        # Reviewers: ids that don't exist are dropped, opinions are flagged.
        claims = [c for rv in run["reviews"] for c in rv["claims"]]
        assert all("E999" not in c["evidence_ids"] for c in claims)
        assert any(not c["supported"] for c in claims)
        # A competitor URL that was not in the search results is removed.
        assert all(c["url"] != "https://not-in-results.example" for c in run["competitors"])
        assert len(run["personas"]) == 6 and run["personas"][1]["round2"]["changed"]

        # Checkpoint 2: challenge, then judge evidence.
        ch = client.post(f"/api/runs/{run_id}/challenge", json={"target": "A2", "text": "Price data is from tiny shops"},
                         headers=WS)
        assert ch.status_code == 200 and ch.json()["challenge"]["outcome"] == "partly"

        bad = client.post(f"/api/runs/{run_id}/review", headers=WS,
                          json={"overrides": {"A1": {"status": "validated", "note": ""}}})
        assert bad.status_code == 400  # an override needs a reason
        trust = {e["id"]: "doubted" for e in run["evidence"] if not e["quote_verified"]}
        r = client.post(f"/api/runs/{run_id}/review", headers=WS, json={
            "trust": trust, "answers": {"Skeptic": "Shops above 50 orders a month pay for help today."}})
        assert r.status_code == 200, r.text

        data = wait_for(client, run_id, "awaiting_decision")
        verdict = data["run"]["verdict"]
        assert verdict["label"] in ("GO", "TEST FIRST", "PIVOT", "RETHINK")
        assert data["run"]["test_plan"]["kill_threshold"]

        # Checkpoint 3: a decision needs a real reason.
        short = client.post(f"/api/runs/{run_id}/decision", headers=WS, json={"choice": "test", "reason": "ok"})
        assert short.status_code == 400
        r = client.post(f"/api/runs/{run_id}/decision", headers=WS, json={
            "choice": "test", "reason": "Price is the open question; I'll run the pre-sale test first.",
            "pass_threshold": "3 of 20 deposits", "kill_threshold": "0 of 20"})
        assert r.status_code == 200
        data = r.json()
        assert data["run"]["status"] == "decided"
        assert set(data["time"]["checkpoints"]) == {"assumptions", "review", "decision"}
        assert data["time"]["saved_minutes"] > 0
        assert data["usage"]["llm_calls"] > 5

        md = client.get(f"/api/runs/{run_id}/report.md").text
        for section in ("## Founder's decision", "## Assumptions and evidence", "## Time saved",
                        "## AI disclosure", "## Sources", "not found word-for-word"):
            assert section in md

        listed = client.get("/api/runs", headers=WS).json()["runs"]
        assert any(x["id"] == run_id for x in listed)
        assert client.get("/api/stats", headers=WS).json()["decided_runs"] == 1


def test_input_validation():
    with TestClient(app) as client:
        assert client.post("/api/runs", json={"idea": "too short"}, headers=WS).status_code == 422
        assert client.post("/api/runs", json={"idea": "x" * 40}).status_code == 400  # no workspace
        assert client.get("/api/runs/nope").status_code == 404
