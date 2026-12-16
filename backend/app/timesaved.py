"""Time-saved meter: measured agent and human time against a manual baseline.

The baseline is an estimate of doing the same step by hand, written down
here so anyone can challenge it (see docs/TIME_SAVED.md for the reasoning).
Measured times come from the run itself: wall-clock seconds for each agent
stage, and the time the founder spent at each checkpoint."""

from __future__ import annotations

from .schemas import Run

# Minutes a solo founder typically spends doing each step manually.
BASELINE_MINUTES = {
    "framing": ("Turn the idea into explicit, testable assumptions", 30),
    "research_per_assumption": ("Desk research for one assumption: search, read, note sources", 25),
    "competitors": ("Find and compare existing alternatives", 45),
    "debating": ("Write a critique of the idea from 4 viewpoints (skeptic, champion, customer, investor)", 60),
    "simulating": ("Draft customer personas and guess their objections and price", 45),
    "finalizing": ("Weigh it all, decide, and design a cheap 48-hour test", 40),
}


def report(run: Run) -> dict:
    n = max(len(run.assumptions), 1)
    baseline_rows = [
        {"step": BASELINE_MINUTES["framing"][0], "minutes": BASELINE_MINUTES["framing"][1]},
        {"step": f"{BASELINE_MINUTES['research_per_assumption'][0]} (×{n})",
         "minutes": BASELINE_MINUTES["research_per_assumption"][1] * n},
    ]
    for key in ("competitors", "debating", "simulating", "finalizing"):
        label, minutes = BASELINE_MINUTES[key]
        baseline_rows.append({"step": label, "minutes": minutes})
    baseline_min = sum(r["minutes"] for r in baseline_rows)

    agent_s = sum(t.seconds for t in run.stages.values())
    human_s = sum(t.seconds for t in run.checkpoints.values())
    spent_min = (agent_s + human_s) / 60
    saved_min = max(baseline_min - spent_min, 0)
    return {
        "baseline_minutes": baseline_min,
        "baseline_rows": baseline_rows,
        "agent_seconds": round(agent_s),
        "human_seconds": round(human_s),
        "spent_minutes": round(spent_min, 1),
        "saved_minutes": round(saved_min),
        "saved_percent": round(saved_min / baseline_min * 100) if baseline_min else 0,
        "complete": run.status == "decided",
        "stages": {k: round(v.seconds, 1) for k, v in run.stages.items()},
        "checkpoints": {k: round(v.seconds, 1) for k, v in run.checkpoints.items()},
    }


def usage_report(run: Run) -> dict:
    calls = sum(u.calls for u in run.usage.models.values())
    tokens_in = sum(u.prompt_tokens for u in run.usage.models.values())
    tokens_out = sum(u.completion_tokens for u in run.usage.models.values())
    return {
        "llm_calls": calls,
        "prompt_tokens": tokens_in,
        "completion_tokens": tokens_out,
        "total_tokens": tokens_in + tokens_out,
        "by_model": {k: v.model_dump() for k, v in run.usage.models.items()},
        "searches": run.usage.searches,
        "pages_fetched": run.usage.pages_fetched,
        "fallbacks": run.usage.fallbacks,
        "cost_usd": 0.0,  # every model used is on a free tier or open-weight
    }
