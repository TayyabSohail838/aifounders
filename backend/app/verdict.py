"""The verdict is computed here, in code, never by a model.

Why: a model can be talked into "yes". A formula can't, and the founder can
see exactly which evidence moved the score and change it by judging that
evidence. Same inputs always give the same verdict.
"""

from __future__ import annotations

from .schemas import AssumptionScore, Run, Verdict

RISK_WEIGHT = {"critical": 3.0, "high": 2.0, "medium": 1.0}
STANCE_SIGN = {"supports": 1.0, "contradicts": -1.0, "neutral": 0.0}
# How much the founder's judgment of a piece of evidence counts.
TRUST_FACTOR = {"trusted": 1.0, None: 0.7, "doubted": 0.0}
UNVERIFIED_QUOTE_FACTOR = 0.4  # quote not found in the page: weak evidence at best
SHRINKAGE = 2.0  # thin evidence pulls the score toward "unknown"
FOUNDER_OVERRIDE = {"validated": 0.8, "invalidated": -0.8}

W_EVIDENCE, W_REVIEWERS, W_PERSONAS = 0.55, 0.25, 0.20

FORMULA = (
    "support(A) = Σ stance·strength·trust / (Σ strength·trust + 2), from −1 to +1. "
    "Evidence score = risk-weighted mean of (support+1)/2. "
    "Overall = 55% evidence + 25% reviewers + 20% synthetic customers. "
    "A critical assumption with support ≤ −0.3 forces PIVOT; critical assumptions "
    "with almost no evidence cap the verdict at TEST FIRST."
)


def score_assumptions(run: Run) -> list[AssumptionScore]:
    scores = []
    for a in run.assumptions:
        if a.founder_status in FOUNDER_OVERRIDE:
            support = FOUNDER_OVERRIDE[a.founder_status]
            coverage = sum(_weight(e) for e in run.evidence if e.assumption_id == a.id)
            scores.append(AssumptionScore(id=a.id, support=support, coverage=round(coverage, 2),
                                          confidence=_confidence(support),
                                          basis="founder_override"))
            continue
        num = den = 0.0
        for e in run.evidence:
            if e.assumption_id != a.id:
                continue
            w = _weight(e)
            num += STANCE_SIGN[e.stance] * w
            # Neutral evidence still counts as "we looked", so it dilutes certainty.
            den += w
        support = num / (den + SHRINKAGE)
        basis = "evidence" if den > 0 else "no_evidence"
        scores.append(AssumptionScore(id=a.id, support=round(support, 3), coverage=round(den, 2),
                                      confidence=_confidence(support), basis=basis))
    return scores


def _weight(e) -> float:
    w = e.strength * TRUST_FACTOR[e.founder_trust]
    if not e.quote_verified:
        w *= UNVERIFIED_QUOTE_FACTOR
    return w


def _confidence(support: float) -> int:
    return round((support + 1) / 2 * 100)


def compute(run: Run) -> Verdict:
    scores = score_assumptions(run)
    by_id = {a.id: a for a in run.assumptions}

    total_w = sum(RISK_WEIGHT[by_id[s.id].risk] for s in scores) or 1.0
    evidence_score = round(sum(s.confidence * RISK_WEIGHT[by_id[s.id].risk] for s in scores) / total_w)

    if run.reviews:
        # A reviewer who cites no evidence at all is heard, but counts half.
        weights = [1.0 if any(c.supported for c in r.claims) else 0.5 for r in run.reviews]
        reviewer_score = round(
            sum(r.score * 10 * w for r, w in zip(run.reviews, weights)) / sum(weights)
        )
    else:
        reviewer_score = 50

    if run.personas:
        points = {"yes": 1.0, "maybe": 0.4, "no": 0.0}
        final = [(p.round2 or p.round1).intent for p in run.personas]
        persona_score = round(sum(points[i] for i in final) / len(final) * 100)
    else:
        persona_score = 50

    overall = round(W_EVIDENCE * evidence_score + W_REVIEWERS * reviewer_score
                    + W_PERSONAS * persona_score)

    reasons: list[str] = []
    critical = [s for s in scores if by_id[s.id].risk == "critical"]
    killers = [s for s in critical if s.support <= -0.3]
    unknown_critical = [s for s in critical if s.basis == "no_evidence" or s.coverage < 1.5]

    if killers:
        label = "PIVOT"
        for s in killers:
            reasons.append(f"{s.id} is critical and the evidence goes against it "
                           f"(support {s.support:+.2f}).")
    elif overall >= 68 and not unknown_critical:
        label = "GO"
        reasons.append(f"Overall {overall}/100 with every critical assumption backed by evidence.")
    elif overall >= 45:
        label = "TEST FIRST"
        reasons.append(f"Overall {overall}/100: promising but not proven.")
    else:
        label = "RETHINK"
        reasons.append(f"Overall {overall}/100: the case is weak on current evidence.")

    if unknown_critical and not killers:
        ids = ", ".join(s.id for s in unknown_critical)
        reasons.append(f"Critical assumptions with too little evidence: {ids}. Test these before building.")
        if label == "GO":
            label = "TEST FIRST"

    overrides = [s.id for s in scores if s.basis == "founder_override"]
    if overrides:
        reasons.append("You overrode the evidence on " + ", ".join(overrides)
                       + ". Your notes on why are in the report.")
    doubted = sum(1 for e in run.evidence if e.founder_trust == "doubted")
    if doubted:
        reasons.append(f"{doubted} piece(s) of evidence you doubted were left out of the score.")
    if persona_score - evidence_score >= 25:
        reasons.append("Synthetic customers are much more positive than the real-world evidence. "
                       "Trust the evidence; personas are not customers.")

    def risk_rank(s: AssumptionScore) -> float:
        return (s.confidence - 50) - 15 * RISK_WEIGHT[by_id[s.id].risk] - (10 if s.coverage < 1.5 else 0)

    riskiest = min(scores, key=risk_rank).id if scores else None

    return Verdict(
        label=label, overall=overall, evidence_score=evidence_score,
        reviewer_score=reviewer_score, persona_score=persona_score,
        assumption_scores=scores, reasons=reasons, riskiest_assumption_id=riskiest,
        formula=FORMULA,
    )
