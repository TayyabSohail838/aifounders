"""Markdown export of a run: everything the founder saw and decided, with sources."""

from __future__ import annotations

from datetime import datetime, timezone

from .schemas import Run
from .timesaved import report as time_report
from .timesaved import usage_report


def _fmt_minutes(minutes: float) -> str:
    h, m = divmod(round(minutes), 60)
    return f"{h} h {m} min" if h else f"{m} min"


def to_markdown(run: Run) -> str:
    idea, v = run.idea, run.verdict
    out: list[str] = []
    w = out.append
    date = datetime.fromtimestamp(run.created_at, tz=timezone.utc).strftime("%Y-%m-%d")
    w(f"# {idea.title or 'Idea validation'}\n")
    w(f"*Proofline validation report · {date} · status: {run.status}*\n")
    if run.demo:
        w("> Sample run included with the app for demonstration.\n")

    w("## The idea\n")
    w(f"> {idea.raw}\n")
    for label, value in (("Problem", idea.problem), ("Customer", idea.customer),
                         ("Solution", idea.solution), ("Business model", idea.business_model),
                         ("Market", idea.market)):
        if value:
            w(f"- **{label}:** {value}")
    w("")

    if run.decision:
        d = run.decision
        w("## Founder's decision\n")
        w(f"**{d.choice.upper()}**: {d.reason}\n")
        if d.pass_threshold or d.kill_threshold:
            w(f"- Pass if: {d.pass_threshold or '—'}\n- Kill if: {d.kill_threshold or '—'}")
        w(f"- Agent recommended: {v.label if v else '—'} "
          f"({'founder agreed' if d.agrees_with_agent else 'founder decided differently'})")
        if run.prediction:
            w(f"- Founder's prediction before the analysis: {run.prediction.expected_verdict} "
              f"at {run.prediction.confidence}% confidence"
              + (f" ({run.prediction.note})" if run.prediction.note else ""))
        w("")

    if v:
        w("## Agent's verdict (computed in code)\n")
        w(f"**{v.label}**, {v.overall}/100 · evidence {v.evidence_score} · reviewers {v.reviewer_score} "
          f"· synthetic customers {v.persona_score}\n")
        for r in v.reasons:
            w(f"- {r}")
        w(f"\n*How it is calculated:* {v.formula}\n")

    w("## Assumptions and evidence\n")
    scores = {s.id: s for s in (v.assumption_scores if v else [])}
    for a in run.assumptions:
        s = scores.get(a.id)
        tail = f" · confidence {s.confidence}/100 ({s.basis.replace('_', ' ')})" if s else ""
        w(f"### {a.id}. {a.statement}\n")
        w(f"*{a.category}, {a.risk} risk, written by {a.origin}{tail}*\n")
        if a.founder_status:
            w(f"**Founder marked it {a.founder_status}:** {a.founder_note}\n")
        items = [e for e in run.evidence if e.assumption_id == a.id]
        if not items:
            w("No web evidence found.\n")
        for e in items:
            src = run.source(e.source_id)
            ref = f"[{src.domain}]({src.url})" if src else e.source_id
            flags = []
            if not e.quote_verified:
                flags.append("quote not found word-for-word in the page")
            if e.founder_trust:
                flags.append(f"founder {e.founder_trust} it")
            flag = f" *({'; '.join(flags)})*" if flags else ""
            w(f"- **{e.id} {e.stance}**, strength {e.strength}/3 — “{e.quote}” — {ref}{flag}")
            if e.reasoning:
                w(f"  - {e.reasoning}")
        w("")

    if run.competitors:
        w("## Competitors and alternatives\n")
        for c in run.competitors:
            name = f"[{c.name}]({c.url})" if c.url else c.name
            w(f"- **{name}**: {c.what_they_do} *Difference:* {c.how_idea_differs}")
        w("")

    if run.reviews:
        w("## Reviewer debate\n")
        for r in run.reviews:
            w(f"### {r.role}: {r.score}/10\n")
            w(r.summary + "\n")
            for c in r.claims:
                cite = ", ".join(c.evidence_ids) if c.supported else "opinion, no evidence cited"
                w(f"- {c.text} *({cite})*")
            w(f"\n**Biggest risk:** {r.biggest_risk}\n")
            w(f"**Question for the founder:** {r.question_for_founder}\n")
            if r.founder_answer:
                w(f"**Founder's answer:** {r.founder_answer}\n")

    if run.personas:
        w("## Synthetic customers (simulation, not evidence)\n")
        w("| Name | Segment | Round 1 | Round 2 | Would pay | Main objection |")
        w("|---|---|---|---|---|---|")
        for p in run.personas:
            r2 = p.round2.intent + (" (changed)" if p.round2.changed else "") if p.round2 else "—"
            w(f"| {p.name} | {p.segment} | {p.round1.intent} | {r2} | {p.round1.max_price} | {p.round1.objection} |")
        w("")

    if run.challenges:
        w("## Founder's challenges\n")
        for c in run.challenges:
            w(f"- **On {c.target}:** {c.text}\n  - *Agent ({c.outcome.replace('_', ' ')}):* {c.response}")
        w("")

    if run.test_plan:
        t = run.test_plan
        w(f"## 48-hour test for {t.assumption_id}\n")
        w(f"**{t.method}**. {t.hypothesis}\n")
        for i, step in enumerate(t.steps, 1):
            w(f"{i}. {step}")
        w(f"\n- Measure: {t.metric}\n- Pass: {t.pass_threshold}\n- Kill: {t.kill_threshold}\n"
          f"- Cost: {t.cost_estimate}\n")

    tr, ur = time_report(run), usage_report(run)
    w("## Time saved\n")
    w(f"- Manual baseline: {_fmt_minutes(tr['baseline_minutes'])}")
    w(f"- Agent time: {_fmt_minutes(tr['agent_seconds'] / 60)}; founder review time: "
      f"{_fmt_minutes(tr['human_seconds'] / 60)}")
    w(f"- **Saved: {_fmt_minutes(tr['saved_minutes'])} ({tr['saved_percent']}%)**\n")

    w("## AI disclosure for this run\n")
    for model, u in ur["by_model"].items():
        w(f"- `{model}`: {u['calls']} calls, {u['prompt_tokens'] + u['completion_tokens']} tokens")
    w(f"- Web searches: {ur['searches']}; pages read: {ur['pages_fetched']}; model fallbacks: {ur['fallbacks']}")
    w("- Cost: 0 (free tiers and open-weight models only)\n")

    if run.sources:
        w("## Sources\n")
        for s in run.sources:
            w(f"- {s.id}: [{s.title or s.domain}]({s.url})")
    return "\n".join(out) + "\n"
