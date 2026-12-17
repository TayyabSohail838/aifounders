"""HTTP API for Proofline. Run with: uv run uvicorn app.main:app --reload"""

from __future__ import annotations

import re
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from . import pipeline, store
from .config import settings
from .demo import ensure_demo_run
from .llm import Keys, LLMError, transcribe
from .report import to_markdown
from .schemas import Run
from .timesaved import BASELINE_MINUTES
from .timesaved import report as time_report
from .timesaved import usage_report


_booted = False


def _boot() -> None:
    """Load the sample run once per process. Called lazily too, because some
    serverless hosts skip ASGI lifespan events."""
    global _booted
    if _booted:
        return
    _booted = True
    try:
        ensure_demo_run()
    except Exception as exc:  # noqa: BLE001 - the app works without the sample
        print(f"[proofline] could not load the sample run: {exc}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not settings.serverless:
        # On serverless hosts other instances may be mid-stage; their leases
        # expire on their own, so nothing is marked as failed there.
        recovered = pipeline.recover_after_restart()
        if recovered:
            print(f"[proofline] marked {recovered} interrupted run(s) as retryable")
    _boot()
    yield


app = FastAPI(title="Proofline API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

WORKSPACE_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_hits: dict[str, deque] = defaultdict(deque)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "DENY"
    return response


def _keys(groq: str | None, gemini: str | None, tavily: str | None) -> Keys:
    clean = lambda v: (v or "").strip()[:200] or None  # noqa: E731
    return Keys.resolve(clean(groq), clean(gemini), clean(tavily))


def _workspace(value: str | None) -> str:
    if not value or not WORKSPACE_RE.match(value):
        raise HTTPException(400, "Missing workspace id.")
    return value


def _rate_limit(request: Request, keys: Keys, bucket: str, limit: int) -> None:
    """Shared free quota protection; visitors using their own key are not limited."""
    if keys.byok or settings.llm_mode == "fake":
        return
    ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "?").split(",")[0]
    window = _hits[f"{bucket}:{ip}"]
    cutoff = time.time() - 3600
    while window and window[0] < cutoff:
        window.popleft()
    if len(window) >= limit:
        raise HTTPException(429, "You've used this demo's shared free quota for the hour. "
                                 "Add your own free Groq key in Settings to keep going.")
    window.append(time.time())


def _load(run_id: str, workspace: str | None = None, write: bool = False) -> Run:
    run = store.get(run_id)
    if not run:
        raise HTTPException(404, "Run not found.")
    if write and (run.demo or run.workspace != workspace):
        raise HTTPException(403, "This run belongs to someone else (or is the read-only sample).")
    return run


def _view(run: Run) -> dict:
    return {
        "run": run.model_dump(),
        "time": time_report(run),
        "usage": usage_report(run),
        "busy": pipeline.is_busy(run.id),
    }


def _guard(fn):
    try:
        return fn()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


# ─────────────────────────── routes ───────────────────────────

@app.get("/api/health")
async def health(x_groq_key: str | None = Header(None), x_gemini_key: str | None = Header(None)):
    keys = _keys(x_groq_key, x_gemini_key, None)
    return {
        "ok": True,
        "llm_mode": settings.llm_mode,
        "providers": {"groq": bool(keys.groq), "gemini": bool(keys.gemini)},
        "provider_order": settings.provider_order,
        "search": "tavily" if settings.tavily_api_key else "duckduckgo",
        "storage": store.KIND,
        "serverless": settings.serverless,
        "voice": bool(keys.groq) or settings.llm_mode == "fake",
        "ready": keys.any_llm() or settings.llm_mode == "fake",
        "using_own_key": keys.byok,
        "baselines": {k: {"label": v[0], "minutes": v[1]} for k, v in BASELINE_MINUTES.items()},
    }


class StartBody(BaseModel):
    idea: str = Field(min_length=20, max_length=3000)
    market: str = Field("", max_length=200)


@app.post("/api/runs")
async def create_run(body: StartBody, request: Request, x_workspace: str | None = Header(None),
                     x_groq_key: str | None = Header(None), x_gemini_key: str | None = Header(None),
                     x_tavily_key: str | None = Header(None)):
    ws = _workspace(x_workspace)
    keys = _keys(x_groq_key, x_gemini_key, x_tavily_key)
    if not keys.any_llm() and settings.llm_mode != "fake":
        raise HTTPException(503, "No AI key is configured on the server. Add a free Groq key in Settings.")
    _rate_limit(request, keys, "runs", settings.runs_per_hour_per_ip)
    run = pipeline.start(body.idea, body.market, ws, keys)
    return _view(run)


@app.get("/api/runs")
async def list_runs(x_workspace: str | None = Header(None)):
    _boot()
    return {"runs": [r.model_dump() for r in store.list_for(_workspace(x_workspace))]}


@app.get("/api/runs/{run_id}")
async def get_run(run_id: str):
    _boot()
    return _view(_load(run_id))


@app.post("/api/runs/{run_id}/advance")
async def advance(run_id: str, x_workspace: str | None = Header(None),
                  x_groq_key: str | None = Header(None), x_gemini_key: str | None = Header(None),
                  x_tavily_key: str | None = Header(None)):
    """Serverless mode: run the waiting stage inside this request and answer
    when it is done. Elsewhere (and when nothing is waiting) it just returns
    the run. The browser keeps polling GET meanwhile to show live progress."""
    _load(run_id, _workspace(x_workspace), write=True)
    run = await pipeline.advance(run_id, _keys(x_groq_key, x_gemini_key, x_tavily_key))
    if not run:
        raise HTTPException(404, "Run not found.")
    return _view(run)


@app.delete("/api/runs/{run_id}")
async def delete_run(run_id: str, x_workspace: str | None = Header(None)):
    _load(run_id, _workspace(x_workspace), write=True)
    if pipeline.is_busy(run_id):
        raise HTTPException(409, "Wait for the current step to finish.")
    store.delete(run_id)
    return {"ok": True}


class AssumptionIn(BaseModel):
    id: str = ""
    statement: str = Field(max_length=400)
    category: str = "desirability"
    risk: str = "high"


class PredictionIn(BaseModel):
    confidence: int = Field(50, ge=0, le=100)
    expected_verdict: str = "TEST FIRST"
    note: str = Field("", max_length=500)


class ApproveBody(BaseModel):
    assumptions: list[AssumptionIn] = Field(min_length=1, max_length=7)
    prediction: PredictionIn


@app.post("/api/runs/{run_id}/assumptions")
async def approve(run_id: str, body: ApproveBody, x_workspace: str | None = Header(None),
                  x_groq_key: str | None = Header(None), x_gemini_key: str | None = Header(None),
                  x_tavily_key: str | None = Header(None)):
    run = _load(run_id, _workspace(x_workspace), write=True)
    keys = _keys(x_groq_key, x_gemini_key, x_tavily_key)
    for a in body.assumptions:
        if a.category not in ("desirability", "viability", "feasibility", "market"):
            a.category = "desirability"
        if a.risk not in ("critical", "high", "medium"):
            a.risk = "high"
    if body.prediction.expected_verdict not in ("GO", "TEST FIRST", "PIVOT", "RETHINK"):
        raise HTTPException(400, "Pick a predicted verdict.")
    _guard(lambda: pipeline.approve_assumptions(
        run, [a.model_dump() for a in body.assumptions], body.prediction.model_dump(), keys))
    return _view(run)


class ChallengeBody(BaseModel):
    target: str = Field(max_length=40)
    text: str = Field(min_length=5, max_length=1500)


@app.post("/api/runs/{run_id}/challenge")
async def challenge(run_id: str, body: ChallengeBody, request: Request,
                    x_workspace: str | None = Header(None), x_groq_key: str | None = Header(None),
                    x_gemini_key: str | None = Header(None)):
    run = _load(run_id, _workspace(x_workspace), write=True)
    keys = _keys(x_groq_key, x_gemini_key, None)
    _rate_limit(request, keys, "challenge", 40)
    try:
        item = await pipeline.challenge(run, body.target, body.text, keys)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(502, pipeline._friendly(exc)) from exc
    return {"challenge": item.model_dump(), **_view(run)}


class ReviewBody(BaseModel):
    trust: dict[str, str] = {}
    overrides: dict[str, dict] = {}
    answers: dict[str, str] = {}


@app.post("/api/runs/{run_id}/review")
async def review(run_id: str, body: ReviewBody, x_workspace: str | None = Header(None),
                 x_groq_key: str | None = Header(None), x_gemini_key: str | None = Header(None)):
    run = _load(run_id, _workspace(x_workspace), write=True)
    keys = _keys(x_groq_key, x_gemini_key, None)
    _guard(lambda: pipeline.submit_review(run, body.trust, body.overrides, body.answers, keys))
    return _view(run)


class DecisionBody(BaseModel):
    choice: str
    reason: str = Field(max_length=2000)
    pass_threshold: str = Field("", max_length=300)
    kill_threshold: str = Field("", max_length=300)


@app.post("/api/runs/{run_id}/decision")
async def decision(run_id: str, body: DecisionBody, x_workspace: str | None = Header(None)):
    if body.choice not in ("go", "test", "pivot", "stop"):
        raise HTTPException(400, "Choose go, test, pivot or stop.")
    run = _load(run_id, _workspace(x_workspace), write=True)
    _guard(lambda: pipeline.decide(run, body.choice, body.reason, body.pass_threshold, body.kill_threshold))
    return _view(run)


@app.post("/api/runs/{run_id}/retry")
async def retry(run_id: str, request: Request, x_workspace: str | None = Header(None),
                x_groq_key: str | None = Header(None), x_gemini_key: str | None = Header(None),
                x_tavily_key: str | None = Header(None)):
    run = _load(run_id, _workspace(x_workspace), write=True)
    keys = _keys(x_groq_key, x_gemini_key, x_tavily_key)
    _rate_limit(request, keys, "retry", 12)
    _guard(lambda: pipeline.retry(run, keys))
    return _view(run)


@app.get("/api/runs/{run_id}/report.md")
async def report_md(run_id: str):
    run = _load(run_id)
    name = re.sub(r"[^a-z0-9]+", "-", (run.idea.title or "proofline").lower()).strip("-") or "proofline"
    return PlainTextResponse(to_markdown(run), media_type="text/markdown; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{name}-report.md"'})


@app.post("/api/transcribe")
async def transcribe_audio(request: Request, audio: UploadFile = File(...),
                           x_groq_key: str | None = Header(None)):
    keys = _keys(x_groq_key, None, None)
    _rate_limit(request, keys, "voice", 60)
    data = await audio.read()
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(413, "Recording is too long; keep it under 2 minutes.")
    if len(data) < 1000:
        raise HTTPException(400, "Didn't catch anything. Try again.")
    try:
        text = await transcribe(data, audio.filename or "voice.webm", audio.content_type or "audio/webm", keys)
    except LLMError as exc:
        raise HTTPException(502, str(exc)) from exc
    return {"text": text}


@app.get("/api/stats")
async def stats(x_workspace: str | None = Header(None)):
    runs = [r for r in store.all_runs(_workspace(x_workspace)) if r.status == "decided"]
    reports = [time_report(r) for r in runs]
    usages = [usage_report(r) for r in runs]
    n = len(reports)
    return {
        "decided_runs": n,
        "total_saved_minutes": sum(r["saved_minutes"] for r in reports),
        "avg_saved_minutes": round(sum(r["saved_minutes"] for r in reports) / n) if n else 0,
        "avg_spent_minutes": round(sum(r["spent_minutes"] for r in reports) / n, 1) if n else 0,
        "avg_tokens": round(sum(u["total_tokens"] for u in usages) / n) if n else 0,
        "avg_calls": round(sum(u["llm_calls"] for u in usages) / n, 1) if n else 0,
        "disagreed_with_agent": sum(1 for r in runs if r.decision and not r.decision.agrees_with_agent),
    }


# ───────────────────── serve the built frontend ─────────────────────

dist: Path = settings.frontend_dist


@app.get("/{path:path}", include_in_schema=False)
async def spa(path: str):
    if path.startswith("api/"):
        return JSONResponse({"detail": "Not found"}, status_code=404)
    if not dist.exists():
        return PlainTextResponse("Proofline API is running. Build the frontend (npm run build) "
                                 "or open the Vite dev server on :5173.")
    target = (dist / path).resolve()
    if path and target.is_file() and dist.resolve() in target.parents:
        return FileResponse(target)
    return FileResponse(dist / "index.html")
