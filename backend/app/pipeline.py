"""The validation agent: a fixed sequence of stages with three human checkpoints.

    framing ─▶ [1 founder edits assumptions + predicts]
            ─▶ researching ─▶ debating ─▶ simulating
            ─▶ [2 founder judges evidence, challenges claims]
            ─▶ finalizing (verdict in code + 48h test)
            ─▶ [3 founder decides and justifies]

Each stage is timed, logged and saved, so the UI can show the agent's work
live and a failed stage can be retried without redoing the others.
"""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from collections.abc import Awaitable, Callable

import httpx

from . import prompts, research, store
from .config import settings
from .llm import LLM, Keys, LLMError
from .outputs import (ChallengeOut, CompetitorsOut, EvidenceOut, FrameOut, PersonasR1Out,
                      PersonasR2Out, QueriesOut, ReviewOut, TestPlanOut)
from .schemas import (Assumption, CallUsage, Challenge, Claim, Competitor, Evidence, Persona, PersonaRound,
                      Review, Run, Source, StageTiming, TestPlan, now)
from .verdict import compute as compute_verdict

MAX_SOURCES_PER_ASSUMPTION = 5
_running: dict[str, asyncio.Task] = {}
# Keys a visitor brought for a run in progress. Memory only, never saved.
_run_keys: dict[str, Keys] = {}


def new_id(prefix: str = "") -> str:
    return prefix + secrets.token_urlsafe(9).replace("-", "x").replace("_", "y")


# ───────────────────────── plumbing ─────────────────────────

class Ctx:
    def __init__(self, run: Run, keys: Keys):
        self.run = run
        self.keys = keys
        self.llm = LLM(keys=keys, on_usage=self._usage, on_event=self._event,
                       on_fallback=self._fallback)
        self._stage = "agent"

    def _usage(self, model: str, prompt_tokens: int, completion_tokens: int) -> None:
        u = self.run.usage.models.setdefault(model, CallUsage())
        u.calls += 1
        u.prompt_tokens += prompt_tokens
        u.completion_tokens += completion_tokens

    def _fallback(self) -> None:
        self.run.usage.fallbacks += 1

    def _event(self, level: str, message: str) -> None:
        self.log(message, level)

    def log(self, message: str, level: str = "info") -> None:
        self.run.log(self._stage, message, level)
        store.save(self.run)


async def _stage(ctx: Ctx, name: str, work: Callable[[Ctx], Awaitable[None]]) -> None:
    run = ctx.run
    ctx._stage = name
    run.status = name  # type: ignore[assignment]
    timing = run.stages.setdefault(name, StageTiming())
    timing.started_at = now()
    store.save(run)
    t0 = time.perf_counter()
    try:
        await work(ctx)
    finally:
        timing.seconds = round(timing.seconds + time.perf_counter() - t0, 2)
        timing.finished_at = now()


def _open_checkpoint(run: Run, name: str) -> None:
    run.checkpoints[name] = StageTiming(started_at=now())


def _close_checkpoint(run: Run, name: str) -> None:
    cp = run.checkpoints.get(name)
    if cp and cp.started_at and not cp.finished_at:
        cp.finished_at = now()
        # Cap at 45 minutes so a tab left open overnight doesn't count as work.
        cp.seconds = round(min(cp.finished_at - cp.started_at, 45 * 60), 1)


async def _execute(run: Run, keys: Keys, coro_factory: Callable[[Ctx], Awaitable[None]],
                   failed_stage_hint: str) -> None:
    ctx = Ctx(run, keys)
    async with ctx.llm:
        try:
            await coro_factory(ctx)
            run.error = None
            run.failed_stage = None
        except Exception as exc:  # noqa: BLE001 - surface any failure to the founder
            run.failed_stage = run.status if run.status != "error" else failed_stage_hint
            run.status = "error"
            run.error = _friendly(exc)
            run.log(run.failed_stage or "agent", run.error, "error")
        finally:
            store.save(run)


def _launch(run: Run, keys: Keys, coro_factory: Callable[[Ctx], Awaitable[None]],
            failed_stage_hint: str) -> None:
    """Single-server mode: start the stage in the background. Serverless mode:
    do nothing here; the browser calls advance(), which runs it in-request."""
    if settings.serverless:
        return
    if run.id in _running and not _running[run.id].done():
        raise RuntimeError("This run is already working.")
    _run_keys[run.id] = keys

    async def wrapper() -> None:
        try:
            await _execute(run, keys, coro_factory, failed_stage_hint)
        finally:
            _run_keys.pop(run.id, None)

    _running[run.id] = asyncio.create_task(wrapper())


# Longer than the host's request limit (Vercel: 300 s), so a lease only
# outlives its request when that request was killed, and then it expires.
LEASE_SECONDS = 320


def _flow_for(status: str) -> tuple[Callable[[Ctx], Awaitable[None]], str] | None:
    if status == "framing":
        return _frame_flow, "framing"
    if status in ("researching", "debating", "simulating"):
        return (lambda ctx: _analysis_flow(ctx, status)), status
    if status == "finalizing":
        return _finalize_flow, "finalizing"
    return None


async def advance(run_id: str, keys: Keys) -> Run | None:
    """Serverless mode: run the stage the run is waiting on, inside this request.
    The lease makes a second tab (or a double click) a no-op instead of a
    duplicate run; a request killed mid-stage leaves a lease that expires, and
    the next advance() redoes that stage."""
    run = store.get(run_id)
    if not run or not settings.serverless:
        return run
    flow = _flow_for(run.status)
    if not flow or not store.claim(run.id, LEASE_SECONDS):
        return run
    try:
        run = store.get(run_id) or run  # re-read: another request may have moved it on
        flow = _flow_for(run.status)
        if flow:
            await _execute(run, keys, *flow)
    finally:
        store.release(run.id)
    return run


def _friendly(exc: Exception) -> str:
    if isinstance(exc, LLMError):
        text = str(exc)
        if "rate limited" in text or "429" in text:
            return ("The free model quota is busy right now. Wait a minute and press Retry, "
                    "or add your own free Groq key in Settings.")
        return text[:400]
    return f"Something went wrong: {type(exc).__name__}: {str(exc)[:300]}"


def is_busy(run_id: str) -> bool:
    if settings.serverless:
        return store.leased(run_id)
    task = _running.get(run_id)
    return bool(task and not task.done())


# ───────────────────────── stage 1: framing ─────────────────────────

def start(idea: str, market: str, workspace: str, keys: Keys) -> Run:
    from .schemas import Idea

    run = Run(id=new_id(), workspace=workspace, idea=Idea(raw=idea.strip(), market=market.strip()))
    run.log("framing", "Reading your idea and looking for the assumptions it rests on.")
    store.save(run)
    _launch(run, keys, _frame_flow, "framing")
    return run


async def _frame_flow(ctx: Ctx) -> None:
    await _stage(ctx, "framing", _frame)
    run = ctx.run
    run.status = "awaiting_assumptions"
    _open_checkpoint(run, "assumptions")
    run.log("checkpoint", "Your turn: edit the assumptions, then record your own prediction.")


async def _frame(ctx: Ctx) -> None:
    run = ctx.run
    user = f"Idea:\n{run.idea.raw}\n\nMarket / country: {run.idea.market or 'not specified'}"
    out = await ctx.llm.json("frame", prompts.FRAME, user, FrameOut, temperature=0.3)
    run.idea.title = out.title[:80]
    run.idea.problem, run.idea.customer = out.problem, out.customer
    run.idea.solution, run.idea.business_model = out.solution, out.business_model
    run.assumptions = [
        Assumption(id=f"A{i}", statement=a.statement, category=a.category,  # type: ignore[arg-type]
                   risk=a.risk, rationale=a.rationale)  # type: ignore[arg-type]
        for i, a in enumerate(out.assumptions[:6], 1)
    ]
    ctx.log(f"Found {len(run.assumptions)} assumptions to test.")


# ───────────────────── checkpoint 1 → analysis ─────────────────────

def approve_assumptions(run: Run, assumptions: list[dict], prediction: dict, keys: Keys) -> Run:
    from .schemas import Prediction

    if run.status != "awaiting_assumptions":
        raise ValueError("Assumptions can only be edited at checkpoint 1.")
    previous = {a.id: a for a in run.assumptions}
    cleaned: list[Assumption] = []
    for i, item in enumerate(assumptions[:7], 1):
        text = str(item.get("statement", "")).strip()
        if len(text) < 8:
            continue
        old = previous.get(str(item.get("id", "")))
        origin = "founder" if not old else ("agent" if old.statement == text else "edited")
        cleaned.append(Assumption(
            id=f"A{i}", statement=text[:400],
            category=item.get("category") or (old.category if old else "desirability"),
            risk=item.get("risk") or (old.risk if old else "high"),
            rationale=(old.rationale if old else str(item.get("rationale", ""))),
            origin=origin,  # type: ignore[arg-type]
        ))
    if len(cleaned) < 2:
        raise ValueError("Keep at least 2 assumptions to test.")
    run.assumptions = cleaned
    run.prediction = Prediction.model_validate(prediction)
    _close_checkpoint(run, "assumptions")
    edited = sum(1 for a in cleaned if a.origin != "agent")
    run.log("checkpoint", f"You approved {len(cleaned)} assumptions ({edited} edited or added) "
                          f"and predicted {run.prediction.expected_verdict} at {run.prediction.confidence}% confidence.")
    run.status = "researching"
    store.save(run)
    _launch(run, keys, _analysis_flow, "researching")
    return run


async def _analysis_flow(ctx: Ctx, start_at: str = "researching") -> None:
    order = ["researching", "debating", "simulating"]
    work = {"researching": _research, "debating": _debate, "simulating": _simulate}
    for name in order[order.index(start_at):]:
        await _stage(ctx, name, work[name])
    run = ctx.run
    run.status = "awaiting_review"
    _open_checkpoint(run, "review")
    run.log("checkpoint", "Your turn: judge the evidence, answer the reviewers, challenge anything.")


# ───────────────────────── stage 2: research ─────────────────────────

async def _research(ctx: Ctx) -> None:
    run = ctx.run
    run.sources, run.evidence, run.competitors = [], [], []

    listing = "\n".join(f"{a.id}: {a.statement}" for a in run.assumptions)
    user = (f"Idea: {run.idea.title} — {run.idea.solution}\nCustomer: {run.idea.customer}\n"
            f"Market: {run.idea.market or 'global'}\n\nAssumptions:\n{listing}")
    plan = await ctx.llm.json("queries", prompts.QUERIES, user, QueriesOut, temperature=0.3)
    by_id = {q.id.strip().upper(): q.queries for q in plan.assumptions}
    for a in run.assumptions:
        a.queries = [q.strip() for q in by_id.get(a.id, [])][:3] or [a.statement[:120]]
    competitor_queries = plan.competitor_queries[:2] or [f"{run.idea.title} alternatives"]
    ctx.log(f"Searching the web with {sum(len(a.queries) for a in run.assumptions) + len(competitor_queries)} queries.")

    search_sem = asyncio.Semaphore(3)

    async def do_search(q: str) -> list[dict]:
        async with search_sem:
            run.usage.searches += 1
            return await research.search(q, 5, ctx.keys.tavily)

    async def do_studies(a: Assumption) -> list[dict]:
        async with search_sem:
            run.usage.searches += 1
            return await research.studies(a.queries[0], 2)

    all_queries = [q for a in run.assumptions for q in a.queries] + competitor_queries
    results, study_lists = await asyncio.gather(
        asyncio.gather(*(do_search(q) for q in all_queries)),
        asyncio.gather(*(do_studies(a) for a in run.assumptions)),
    )
    by_query = dict(zip(all_queries, results))
    studies_by_assumption = {a.id: st for a, st in zip(run.assumptions, study_lists)}
    n_studies = sum(len(x) for x in study_lists)
    if n_studies:
        ctx.log(f"Found {n_studies} research papers (OpenAlex) to check against the assumptions.")
    if not any(results):
        ctx.log("Web search returned nothing (search may be blocked). Continuing with no web evidence: "
                "scores will stay near 'unknown'.", "warn")

    # Pick sources per assumption: take results from every query in turn (so the
    # "against" query is heard too), rank by relevance, one page per domain.
    url_to_source: dict[str, Source] = {}
    per_assumption: dict[str, list[Source]] = {}
    pre_texts: dict[str, str] = {}  # study abstracts: no need to fetch
    for a in run.assumptions:
        focus = a.statement + " " + " ".join(a.queries)
        lists = [by_query.get(q, []) for q in a.queries]
        candidates: list[tuple[float, dict]] = []
        seen_urls: set[str] = set()
        for rank in range(max((len(x) for x in lists), default=0)):
            for qi, results_q in enumerate(lists):
                if rank >= len(results_q):
                    continue
                r = results_q[rank]
                url = r["url"].split("#")[0]
                if url in seen_urls or research.domain_of(url) in research.SKIP_DOMAINS:
                    continue
                seen_urls.add(url)
                score = research.relevance(r.get("title", "") + " " + r.get("snippet", ""), focus) - 0.4 * rank
                candidates.append((score, r))
        # Research papers first (they carry the statistics), then the best web pages.
        studies = [(100.0, st) for st in studies_by_assumption.get(a.id, [])]
        picked: list[Source] = []
        domains: set[str] = set()
        for _, r in studies + sorted(candidates, key=lambda c: -c[0]):
            url = r["url"].split("#")[0]
            domain = research.domain_of(url)
            if "text" in r:
                pre_texts[url] = r["text"]
            elif domain in domains:
                continue
            domains.add(domain)
            src = url_to_source.get(url)
            if src is None:
                src = Source(id=f"S{len(url_to_source) + 1}", url=url, title=r.get("title", "")[:200],
                             domain=domain, snippet=r.get("snippet", ""))
                url_to_source[url] = src
            picked.append(src)
            if len(picked) >= MAX_SOURCES_PER_ASSUMPTION:
                break
        per_assumption[a.id] = picked

    to_fetch = {s.url: s for picked in per_assumption.values() for s in picked}
    fetch_sem = asyncio.Semaphore(6)
    texts: dict[str, str] = {}

    async with httpx.AsyncClient() as client:
        async def do_fetch(src: Source) -> None:
            if src.url in pre_texts:
                src.fetched = True
                texts[src.id] = pre_texts[src.url]
                return
            async with fetch_sem:
                text = await research.fetch_text(src.url, client)
            if text:
                run.usage.pages_fetched += 1
                src.fetched = True
            texts[src.id] = text or src.snippet

        await asyncio.gather(*(do_fetch(s) for s in to_fetch.values()))
    run.sources = list(url_to_source.values())
    ctx.log(f"Read {sum(1 for s in to_fetch.values() if s.fetched)} of {len(to_fetch)} sources; "
            "extracting evidence now.")

    async def extract(a: Assumption) -> list[Evidence]:
        sources = per_assumption.get(a.id, [])
        if not sources:
            return []
        focus = a.statement + " " + " ".join(a.queries)
        blocks = []
        shown: dict[str, str] = {}
        for s in sources:
            excerpt = research.best_excerpt(texts.get(s.id, ""), focus, 1400)
            if len(excerpt) < 60:
                excerpt = s.snippet
            if not excerpt:
                continue
            shown[s.id] = excerpt
            s.excerpt = excerpt
            blocks.append(f"[{s.id}] {s.title} ({s.domain})\n{excerpt}")
        if not blocks:
            return []
        user = (f"Assumption {a.id}: {a.statement}\nContext: {run.idea.title}, market: "
                f"{run.idea.market or 'global'}\n\nSources:\n\n" + "\n\n".join(blocks))
        try:
            out = await ctx.llm.json("evidence", prompts.EVIDENCE, user, EvidenceOut, temperature=0.1,
                                     max_tokens=3000, reasoning="medium")
        except LLMError as exc:
            ctx.log(f"Could not extract evidence for {a.id}: {str(exc)[:120]}", "warn")
            return []
        items = []
        for item in out.evidence[:4]:
            sid = item.source_id.strip().upper().strip("[]")
            if sid not in shown:
                continue  # cites a source it was not shown: drop it
            items.append(Evidence(
                id="", assumption_id=a.id, source_id=sid, quote=item.quote.strip()[:400],
                stance=item.stance, strength=item.strength,  # type: ignore[arg-type]
                reasoning=item.reasoning[:400],
                quote_verified=research.quote_in_source(item.quote, shown[sid]),
            ))
        return items

    found = await asyncio.gather(*(extract(a) for a in run.assumptions))
    for items in found:
        for e in items:
            e.id = f"E{len(run.evidence) + 1}"
            run.evidence.append(e)
    unverified = sum(1 for e in run.evidence if not e.quote_verified)
    ctx.log(f"Collected {len(run.evidence)} pieces of evidence from {len(run.sources)} sources"
            + (f"; {unverified} quote(s) could not be found word-for-word in the page and are down-weighted."
               if unverified else "; every quote was found in its source."))

    # Competitors, from search snippets only (cheap).
    rows, seen = [], set()
    for q in competitor_queries:
        for r in by_query.get(q, []):
            if r["url"] in seen:
                continue
            seen.add(r["url"])
            rows.append(f"- {r['title']} | {r['url']} | {r.get('snippet', '')[:240]}")
    if rows:
        try:
            out = await ctx.llm.json(
                "competitors", prompts.COMPETITORS,
                f"Idea: {run.idea.title}: {run.idea.solution}\n\nSearch results:\n" + "\n".join(rows[:12]),
                CompetitorsOut, temperature=0.2, max_tokens=1200)
            for c in out.competitors[:5]:
                url = c.url if c.url and c.url in seen else None
                run.competitors.append(Competitor(name=c.name[:80], url=url, what_they_do=c.what_they_do,
                                                  how_idea_differs=c.how_idea_differs))
            ctx.log(f"Found {len(run.competitors)} competitors or alternatives.")
        except LLMError as exc:
            ctx.log(f"Competitor scan skipped: {str(exc)[:120]}", "warn")


def _evidence_digest(run: Run, limit: int = 3500) -> str:
    lines = []
    for e in run.evidence:
        src = run.source(e.source_id)
        flag = "" if e.quote_verified else " [quote not verified]"
        trust = f" [founder: {e.founder_trust}]" if e.founder_trust else ""
        lines.append(f"{e.id} ({e.assumption_id}, {e.stance}, strength {e.strength}, "
                     f"{src.domain if src else '?'}){flag}{trust}: \"{e.quote[:220]}\"")
    text = "\n".join(lines) or "(no web evidence was found)"
    return text[:limit]


def _idea_brief(run: Run) -> str:
    assumptions = "\n".join(f"{a.id} [{a.risk}]: {a.statement}" for a in run.assumptions)
    comps = "\n".join(f"- {c.name}: {c.what_they_do}" for c in run.competitors) or "(none found)"
    return (f"Idea: {run.idea.title}\nProblem: {run.idea.problem}\nCustomer: {run.idea.customer}\n"
            f"Solution: {run.idea.solution}\nBusiness model: {run.idea.business_model}\n"
            f"Market: {run.idea.market or 'global'}\n\nAssumptions:\n{assumptions}\n\n"
            f"Competitors:\n{comps}")


# ───────────────────────── stage 3: debate ─────────────────────────

async def _debate(ctx: Ctx) -> None:
    run = ctx.run
    valid_ids = {e.id for e in run.evidence}
    brief = _idea_brief(run) + "\n\nEvidence:\n" + _evidence_digest(run)
    ctx.log("Four reviewers are reading the evidence: Skeptic, Champion, Customer, Investor.")

    async def review(role: str, persona: str) -> Review | None:
        try:
            out = await ctx.llm.json(f"review:{role}", prompts.REVIEW.format(persona=persona), brief,
                                     ReviewOut, temperature=0.6, max_tokens=1400)
        except LLMError as exc:
            ctx.log(f"The {role} could not review: {str(exc)[:100]}", "warn")
            return None
        claims = []
        for c in out.claims[:3]:
            ids = [i for i in c.evidence_ids if i in valid_ids]
            claims.append(Claim(text=c.text, evidence_ids=ids, supported=bool(ids)))
        return Review(role=role, score=out.score, summary=out.summary, claims=claims,
                      biggest_risk=out.biggest_risk, question_for_founder=out.question_for_founder)

    results = await asyncio.gather(*(review(r, p) for r, p in prompts.REVIEWERS.items()))
    run.reviews = [r for r in results if r]
    if not run.reviews:
        raise LLMError("No reviewer could run. Press Retry in a minute.")
    unsupported = sum(1 for r in run.reviews for c in r.claims if not c.supported)
    ctx.log("Reviews in: " + ", ".join(f"{r.role} {r.score}/10" for r in run.reviews)
            + (f". {unsupported} claim(s) cite no evidence and are marked as opinion." if unsupported else "."))


# ───────────────────────── stage 4: simulate ─────────────────────────

async def _simulate(ctx: Ctx) -> None:
    run = ctx.run
    pitch = (f"Pitch: {run.idea.title}. {run.idea.solution}\nFor: {run.idea.customer}\n"
             f"Business model: {run.idea.business_model}\nMarket: {run.idea.market or 'global'}")
    ctx.log("Simulating 6 synthetic customers (round 1: each reacts alone).")
    try:
        r1 = await ctx.llm.json("personas:r1", prompts.PERSONAS_R1, pitch, PersonasR1Out,
                                temperature=0.8, max_tokens=2200)
    except LLMError as exc:
        ctx.log(f"Customer simulation skipped: {str(exc)[:120]}", "warn")
        run.personas = []
        return
    run.personas = [
        Persona(name=p.name, segment=p.segment, profile=p.profile, current_solution=p.current_solution,
                round1=PersonaRound(reaction=p.reaction, intent=p.intent, max_price=p.max_price,  # type: ignore[arg-type]
                                    objection=p.objection))
        for p in r1.personas[:6]
    ]
    room = "\n".join(f"{p.name} ({p.segment}): intent {p.round1.intent}. \"{p.round1.reaction}\" "
                     f"Objection: {p.round1.objection}" for p in run.personas)
    ctx.log("Round 2: the customers hear each other and may change their minds.")
    try:
        r2 = await ctx.llm.json("personas:r2", prompts.PERSONAS_R2, pitch + "\n\nRound 1:\n" + room,
                                PersonasR2Out, temperature=0.6, max_tokens=1600)
        by_name = {p.name.strip().lower(): p for p in r2.personas}
        for i, persona in enumerate(run.personas):
            upd = by_name.get(persona.name.strip().lower()) or (r2.personas[i] if i < len(r2.personas) else None)
            if upd:
                persona.round2 = PersonaRound(
                    reaction=upd.reaction, intent=upd.intent,  # type: ignore[arg-type]
                    max_price=persona.round1.max_price, objection=persona.round1.objection,
                    changed=upd.intent != persona.round1.intent, why_changed=upd.why_changed)
    except LLMError as exc:
        ctx.log(f"Round 2 skipped: {str(exc)[:120]}", "warn")
    yes = sum(1 for p in run.personas if (p.round2 or p.round1).intent == "yes")
    changed = sum(1 for p in run.personas if p.round2 and p.round2.changed)
    ctx.log(f"{yes} of {len(run.personas)} synthetic customers would try it; {changed} changed their mind. "
            "Remember: these are simulations, not customers.")


# ───────────────────── checkpoint 2: challenge ─────────────────────

async def challenge(run: Run, target: str, text: str, keys: Keys) -> Challenge:
    if run.status not in ("awaiting_review", "awaiting_decision"):
        raise ValueError("You can challenge the analysis once it is ready.")
    text = text.strip()
    if len(text) < 5:
        raise ValueError("Write what you disagree with.")
    focus = ""
    if target.startswith("A") and (a := run.assumption(target)):
        focus = f"The founder challenges assumption {a.id}: {a.statement}"
    elif target.startswith("E") and (e := next((x for x in run.evidence if x.id == target), None)):
        focus = f"The founder challenges evidence {e.id} (for {e.assumption_id}): \"{e.quote}\""
    elif target in {r.role for r in run.reviews}:
        r = next(x for x in run.reviews if x.role == target)
        focus = f"The founder challenges the {r.role}'s review: {r.summary} Risk: {r.biggest_risk}"
    elif target == "verdict" and run.verdict:
        focus = f"The founder challenges the verdict {run.verdict.label}: {'; '.join(run.verdict.reasons)}"
    else:
        focus = "The founder challenges the analysis in general."
    user = (_idea_brief(run) + "\n\nEvidence:\n" + _evidence_digest(run, 3000)
            + f"\n\n{focus}\nFounder's challenge: {text[:1500]}")
    ctx = Ctx(run, keys)
    async with ctx.llm:
        out = await ctx.llm.json("challenge", prompts.CHALLENGE, user, ChallengeOut, temperature=0.3,
                                 max_tokens=900)
    valid = {e.id for e in run.evidence}
    item = Challenge(id=f"C{len(run.challenges) + 1}", target=target, text=text[:1500],
                     response=out.response[:1500], outcome=out.outcome,  # type: ignore[arg-type]
                     evidence_ids=[i for i in out.evidence_ids if i in valid],
                     suggested_status=out.suggested_status)  # type: ignore[arg-type]
    run.challenges.append(item)
    run.log("checkpoint", f"You challenged {target}; the agent {item.outcome.replace('agent_', '')}.")
    store.save(run)
    return item


# ───────────────────── checkpoint 2 → finalize ─────────────────────

def submit_review(run: Run, trust: dict[str, str], overrides: dict[str, dict], answers: dict[str, str],
                  keys: Keys) -> Run:
    if run.status != "awaiting_review":
        raise ValueError("The review checkpoint is not open.")
    for e in run.evidence:
        value = trust.get(e.id)
        e.founder_trust = value if value in ("trusted", "doubted") else None  # type: ignore[assignment]
    for a in run.assumptions:
        o = overrides.get(a.id) or {}
        status = o.get("status")
        a.founder_status = status if status in ("validated", "invalidated", "unsure") else None
        a.founder_note = str(o.get("note", ""))[:600]
        if a.founder_status in ("validated", "invalidated") and len(a.founder_note.strip()) < 10:
            raise ValueError(f"Explain in a sentence why you marked {a.id} as {a.founder_status}.")
    for r in run.reviews:
        r.founder_answer = str(answers.get(r.role, ""))[:1000]
    _close_checkpoint(run, "review")
    judged = sum(1 for e in run.evidence if e.founder_trust)
    run.log("checkpoint", f"You judged {judged} of {len(run.evidence)} evidence items, "
                          f"answered {sum(1 for r in run.reviews if r.founder_answer.strip())} reviewer questions.")
    run.status = "finalizing"
    store.save(run)
    _launch(run, keys, _finalize_flow, "finalizing")
    return run


async def _finalize_flow(ctx: Ctx) -> None:
    await _stage(ctx, "finalizing", _finalize)
    run = ctx.run
    run.status = "awaiting_decision"
    _open_checkpoint(run, "decision")
    run.log("checkpoint", "Your turn: make the call. The agent recommends; you decide.")


async def _finalize(ctx: Ctx) -> None:
    run = ctx.run
    run.verdict = compute_verdict(run)
    ctx.log(f"Verdict computed in code: {run.verdict.label} ({run.verdict.overall}/100).")
    target = run.assumption(run.verdict.riskiest_assumption_id or "") or run.assumptions[0]
    related = [e for e in run.evidence if e.assumption_id == target.id]
    user = (_idea_brief(run) + f"\n\nRiskiest assumption {target.id}: {target.statement}\n"
            + "Evidence so far:\n" + ("\n".join(f"- {e.stance}: \"{e.quote[:200]}\"" for e in related) or "none")
            + (f"\nFounder's note: {target.founder_note}" if target.founder_note else ""))
    try:
        out = await ctx.llm.json("test_plan", prompts.TEST_PLAN, user, TestPlanOut, temperature=0.4,
                                 max_tokens=1200)
        run.test_plan = TestPlan(assumption_id=target.id, **out.model_dump())
        ctx.log(f"Drafted a {run.test_plan.duration_hours}-hour test for {target.id}: {run.test_plan.method}.")
    except LLMError as exc:
        ctx.log(f"Could not draft the test plan: {str(exc)[:120]}", "warn")


# ───────────────────── checkpoint 3: decision ─────────────────────

AGENT_TO_CHOICE = {"GO": "go", "TEST FIRST": "test", "PIVOT": "pivot", "RETHINK": "stop"}


def decide(run: Run, choice: str, reason: str, pass_threshold: str, kill_threshold: str) -> Run:
    from .schemas import Decision

    if run.status != "awaiting_decision":
        raise ValueError("The decision checkpoint is not open.")
    if len(reason.strip()) < 15:
        raise ValueError("Write at least one sentence on why. This is the part only you can do.")
    agrees = bool(run.verdict) and AGENT_TO_CHOICE.get(run.verdict.label) == choice
    run.decision = Decision(choice=choice, reason=reason.strip()[:2000],  # type: ignore[arg-type]
                            pass_threshold=pass_threshold.strip()[:300],
                            kill_threshold=kill_threshold.strip()[:300], agrees_with_agent=agrees)
    _close_checkpoint(run, "decision")
    run.status = "decided"
    run.log("checkpoint", f"You decided: {choice.upper()}"
                          + ("" if agrees else " — different from the agent's recommendation, which is your call."))
    store.save(run)
    return run


# ───────────────────────── retry ─────────────────────────

def retry(run: Run, keys: Keys) -> Run:
    if run.status != "error":
        raise ValueError("Only a failed run can be retried.")
    stage = run.failed_stage or "framing"
    run.error = None
    run.log(stage, "Retrying from this step.")
    if stage == "framing":
        _launch(run, keys, _frame_flow, "framing")
    elif stage in ("researching", "debating", "simulating"):
        _launch(run, keys, lambda ctx: _analysis_flow(ctx, stage), stage)
    elif stage == "finalizing":
        _launch(run, keys, _finalize_flow, "finalizing")
    else:
        raise ValueError(f"Can't retry from {stage}.")
    run.status = stage  # type: ignore[assignment]
    store.save(run)
    return run


def recover_after_restart() -> int:
    count = 0
    for run in store.stale_running():
        run.failed_stage = run.status
        run.status = "error"
        run.error = "The server restarted while this step was running. Press Retry to continue."
        store.save(run)
        count += 1
    return count


def dump(run: Run) -> str:
    return json.dumps(run.model_dump(), ensure_ascii=False)
