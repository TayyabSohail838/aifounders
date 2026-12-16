"""Lenient shapes for model replies. Models drift ("Critical", "8/10",
"Supports"), so values are normalised before strict validation."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, field_validator


def _pick(value: Any, allowed: tuple[str, ...], default: str) -> str:
    text = str(value or "").strip().lower()
    for option in allowed:
        if text.startswith(option[:5]):
            return option
    return default


def _int(value: Any, lo: int, hi: int, default: int) -> int:
    match = re.search(r"\d+", str(value))
    if not match:
        return default
    return max(lo, min(hi, int(match.group())))


class FramedAssumption(BaseModel):
    statement: str
    category: str = "desirability"
    risk: str = "high"
    rationale: str = ""

    @field_validator("category", mode="before")
    @classmethod
    def _cat(cls, v: Any) -> str:
        return _pick(v, ("desirability", "viability", "feasibility", "market"), "desirability")

    @field_validator("risk", mode="before")
    @classmethod
    def _risk(cls, v: Any) -> str:
        return _pick(v, ("critical", "high", "medium"), "high")


class FrameOut(BaseModel):
    title: str = ""
    problem: str = ""
    customer: str = ""
    solution: str = ""
    business_model: str = ""
    assumptions: list[FramedAssumption]

    @field_validator("assumptions")
    @classmethod
    def _enough(cls, v: list) -> list:
        if len(v) < 3:
            raise ValueError("need at least 3 assumptions")
        return v[:7]


class QueryItem(BaseModel):
    id: str
    queries: list[str] = []


class QueriesOut(BaseModel):
    assumptions: list[QueryItem] = []
    competitor_queries: list[str] = []


class EvidenceItem(BaseModel):
    source_id: str
    quote: str
    stance: str = "neutral"
    strength: int = 2
    reasoning: str = ""

    @field_validator("stance", mode="before")
    @classmethod
    def _stance(cls, v: Any) -> str:
        return _pick(v, ("supports", "contradicts", "neutral"), "neutral")

    @field_validator("strength", mode="before")
    @classmethod
    def _strength(cls, v: Any) -> int:
        return _int(v, 1, 3, 2)


class EvidenceOut(BaseModel):
    evidence: list[EvidenceItem] = []


class CompetitorItem(BaseModel):
    name: str
    url: str | None = None
    what_they_do: str = ""
    how_idea_differs: str = ""


class CompetitorsOut(BaseModel):
    competitors: list[CompetitorItem] = []


class ClaimItem(BaseModel):
    text: str
    evidence_ids: list[str] = []

    @field_validator("evidence_ids", mode="before")
    @classmethod
    def _ids(cls, v: Any) -> list[str]:
        if isinstance(v, str):
            v = re.findall(r"E\d+", v)
        return [str(x).strip().upper() for x in (v or [])]


class ReviewOut(BaseModel):
    score: int = 5
    summary: str = ""
    claims: list[ClaimItem] = []
    biggest_risk: str = ""
    question_for_founder: str = ""

    @field_validator("score", mode="before")
    @classmethod
    def _score(cls, v: Any) -> int:
        return _int(v, 1, 10, 5)


def _intent(v: Any) -> str:
    return _pick(v, ("yes", "maybe", "no"), "maybe")


class PersonaR1(BaseModel):
    name: str
    segment: str = ""
    profile: str = ""
    current_solution: str = ""
    reaction: str = ""
    intent: str = "maybe"
    max_price: str = ""
    objection: str = ""

    @field_validator("intent", mode="before")
    @classmethod
    def _norm_intent(cls, v: Any) -> str:
        return _intent(v)


class PersonasR1Out(BaseModel):
    personas: list[PersonaR1]


class PersonaR2(BaseModel):
    name: str = ""
    reaction: str = ""
    intent: str = "maybe"
    changed: bool = False
    why_changed: str = ""

    @field_validator("intent", mode="before")
    @classmethod
    def _norm_intent(cls, v: Any) -> str:
        return _intent(v)


class PersonasR2Out(BaseModel):
    personas: list[PersonaR2]


class ChallengeOut(BaseModel):
    response: str
    outcome: str = "partly"
    evidence_ids: list[str] = []
    suggested_status: str | None = None

    @field_validator("outcome", mode="before")
    @classmethod
    def _outcome(cls, v: Any) -> str:
        text = str(v or "").lower()
        if "concede" in text:
            return "agent_concedes"
        if "hold" in text:
            return "agent_holds"
        return "partly"

    @field_validator("suggested_status", mode="before")
    @classmethod
    def _status(cls, v: Any) -> str | None:
        text = str(v or "").strip().lower()
        return text if text in ("validated", "invalidated", "unsure") else None

    @field_validator("evidence_ids", mode="before")
    @classmethod
    def _ids(cls, v: Any) -> list[str]:
        text = " ".join(map(str, v)) if isinstance(v, list) else str(v or "")
        return re.findall(r"E\d+", text)


class TestPlanOut(BaseModel):
    __test__ = False

    hypothesis: str
    method: str
    steps: list[str] = []
    metric: str = ""
    pass_threshold: str = ""
    kill_threshold: str = ""
    cost_estimate: str = ""
    duration_hours: int = 48

    @field_validator("duration_hours", mode="before")
    @classmethod
    def _hours(cls, v: Any) -> int:
        return _int(v, 1, 168, 48)
