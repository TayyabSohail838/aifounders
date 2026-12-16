"""The shape of a validation run. One run is stored as one JSON document."""

from __future__ import annotations

import time
from typing import Literal

from pydantic import BaseModel, Field

Category = Literal["desirability", "viability", "feasibility", "market"]
Risk = Literal["critical", "high", "medium"]
Stance = Literal["supports", "contradicts", "neutral"]
Intent = Literal["yes", "maybe", "no"]
Trust = Literal["trusted", "doubted"]
FounderStatus = Literal["validated", "invalidated", "unsure"]
Choice = Literal["go", "test", "pivot", "stop"]

Status = Literal[
    "framing",               # agent turns the raw idea into testable assumptions
    "awaiting_assumptions",  # CHECKPOINT 1: founder edits assumptions + records a prediction
    "researching",           # web search, page reading, evidence extraction
    "debating",              # four reviewers argue, citing evidence
    "simulating",            # synthetic customers react in two rounds
    "awaiting_review",       # CHECKPOINT 2: founder judges evidence and challenges claims
    "finalizing",            # verdict computed in code, 48-hour test drafted
    "awaiting_decision",     # CHECKPOINT 3: founder makes and justifies the call
    "decided",
    "error",
]


def now() -> float:
    return round(time.time(), 3)


class Idea(BaseModel):
    raw: str
    market: str = ""
    title: str = ""
    problem: str = ""
    customer: str = ""
    solution: str = ""
    business_model: str = ""


class Assumption(BaseModel):
    id: str
    statement: str
    category: Category = "desirability"
    risk: Risk = "high"
    rationale: str = ""
    origin: Literal["agent", "edited", "founder"] = "agent"
    queries: list[str] = []
    founder_status: FounderStatus | None = None
    founder_note: str = ""


class Source(BaseModel):
    id: str
    url: str
    title: str = ""
    domain: str = ""
    snippet: str = ""
    fetched: bool = False
    excerpt: str = ""  # cleaned page text the model actually saw


class Evidence(BaseModel):
    id: str
    assumption_id: str
    source_id: str
    quote: str
    stance: Stance
    strength: int = Field(2, ge=1, le=3)
    reasoning: str = ""
    quote_verified: bool = False
    founder_trust: Trust | None = None


class Competitor(BaseModel):
    name: str
    url: str | None = None
    what_they_do: str = ""
    how_idea_differs: str = ""


class Claim(BaseModel):
    text: str
    evidence_ids: list[str] = []
    supported: bool = False


class Review(BaseModel):
    role: str
    score: int = Field(5, ge=1, le=10)
    summary: str = ""
    claims: list[Claim] = []
    biggest_risk: str = ""
    question_for_founder: str = ""
    founder_answer: str = ""


class PersonaRound(BaseModel):
    reaction: str = ""
    intent: Intent = "maybe"
    max_price: str = ""
    objection: str = ""
    changed: bool = False
    why_changed: str = ""


class Persona(BaseModel):
    name: str
    segment: str = ""
    profile: str = ""
    current_solution: str = ""
    round1: PersonaRound = PersonaRound()
    round2: PersonaRound | None = None


class Challenge(BaseModel):
    id: str
    target: str  # assumption id, evidence id, reviewer role or "verdict"
    text: str
    response: str = ""
    outcome: Literal["agent_concedes", "agent_holds", "partly"] = "partly"
    evidence_ids: list[str] = []
    suggested_status: FounderStatus | None = None
    created_at: float = Field(default_factory=now)


class AssumptionScore(BaseModel):
    id: str
    support: float          # -1 (contradicted) .. +1 (supported)
    coverage: float         # weighted amount of evidence the score rests on
    confidence: int         # 0..100
    basis: Literal["evidence", "founder_override", "no_evidence"]


class Verdict(BaseModel):
    label: Literal["GO", "TEST FIRST", "PIVOT", "RETHINK"]
    overall: int
    evidence_score: int
    reviewer_score: int
    persona_score: int
    assumption_scores: list[AssumptionScore]
    reasons: list[str]
    riskiest_assumption_id: str | None = None
    formula: str = ""


class TestPlan(BaseModel):
    __test__ = False  # not a pytest test class

    assumption_id: str
    hypothesis: str
    method: str
    steps: list[str] = []
    metric: str = ""
    pass_threshold: str = ""
    kill_threshold: str = ""
    cost_estimate: str = ""
    duration_hours: int = 48


class Prediction(BaseModel):
    confidence: int = Field(50, ge=0, le=100)
    expected_verdict: Literal["GO", "TEST FIRST", "PIVOT", "RETHINK"] = "TEST FIRST"
    note: str = ""


class Decision(BaseModel):
    choice: Choice
    reason: str
    pass_threshold: str = ""
    kill_threshold: str = ""
    agrees_with_agent: bool = True
    decided_at: float = Field(default_factory=now)


class StageTiming(BaseModel):
    started_at: float | None = None
    finished_at: float | None = None
    seconds: float = 0.0


class CallUsage(BaseModel):
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0


class Usage(BaseModel):
    models: dict[str, CallUsage] = {}  # "provider/model" -> usage
    searches: int = 0
    pages_fetched: int = 0
    fallbacks: int = 0


class Event(BaseModel):
    ts: float = Field(default_factory=now)
    stage: str
    message: str
    level: Literal["info", "warn", "error"] = "info"


class Run(BaseModel):
    id: str
    workspace: str
    created_at: float = Field(default_factory=now)
    updated_at: float = Field(default_factory=now)
    status: Status = "framing"
    error: str | None = None
    failed_stage: str | None = None
    demo: bool = False

    idea: Idea
    prediction: Prediction | None = None
    assumptions: list[Assumption] = []
    sources: list[Source] = []
    evidence: list[Evidence] = []
    competitors: list[Competitor] = []
    reviews: list[Review] = []
    personas: list[Persona] = []
    challenges: list[Challenge] = []
    verdict: Verdict | None = None
    test_plan: TestPlan | None = None
    decision: Decision | None = None

    stages: dict[str, StageTiming] = {}       # agent work, wall-clock
    checkpoints: dict[str, StageTiming] = {}  # human work, wall-clock
    usage: Usage = Usage()
    events: list[Event] = []

    def log(self, stage: str, message: str, level: str = "info") -> None:
        self.events.append(Event(stage=stage, message=message, level=level))  # type: ignore[arg-type]
        if len(self.events) > 400:
            self.events = self.events[-400:]

    def assumption(self, aid: str) -> Assumption | None:
        return next((a for a in self.assumptions if a.id == aid), None)

    def source(self, sid: str) -> Source | None:
        return next((s for s in self.sources if s.id == sid), None)


class RunSummary(BaseModel):
    id: str
    title: str
    status: Status
    created_at: float
    verdict: str | None = None
    decision: str | None = None
    demo: bool = False
