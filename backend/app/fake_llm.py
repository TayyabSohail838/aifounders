"""Deterministic offline stand-in for models and search (LLM_MODE=fake).

Used by the test suite and for trying the interface without any API key.
Its answers are clearly canned; never present them as analysis."""

from __future__ import annotations

import hashlib
import re

PAGE = (
    "Small business finance report.\n"
    "A survey of 400 small online shops found that 62 percent of owners spend more than four hours "
    "a week on bookkeeping and invoicing.\n"
    "Most owners said they would rather pay a freelancer than learn accounting software themselves.\n"
    "However, 48 percent of shops with under 20 orders a month said they would not pay more than "
    "10 dollars a month for any finance tool.\n"
    "Several marketplaces for freelance accountants already exist, including large general platforms "
    "where bookkeepers compete mainly on price.\n"
    "Trust is the main barrier: owners worry about sharing bank access with a stranger."
)
QUOTES = [
    ("62 percent of owners spend more than four hours a week on bookkeeping and invoicing", "supports", 3),
    ("48 percent of shops with under 20 orders a month said they would not pay more than 10 dollars a month",
     "contradicts", 3),
    ("Trust is the main barrier: owners worry about sharing bank access with a stranger", "contradicts", 2),
    ("Most owners said they would rather pay a freelancer than learn accounting software themselves",
     "supports", 2),
]


def search_results(query: str) -> list[dict]:
    h = hashlib.md5(query.encode()).hexdigest()[:6]
    return [
        {"url": f"https://source{i}.example.org/report-{h}", "title": f"Report {i} on {query[:40]}",
         "snippet": PAGE.split("\n")[1 + i % 4][:200]}
        for i in range(3)
    ]


def page_text(url: str) -> str:
    return PAGE


def respond(purpose: str, user: str) -> dict:
    if purpose == "frame":
        return {
            "title": "Bookkeeper Match",
            "problem": "Small online shop owners lose hours every week on bookkeeping.",
            "customer": "Owners of online shops with 20-500 orders a month",
            "solution": "A marketplace matching shops with vetted freelance bookkeepers.",
            "business_model": "15% commission on each monthly bookkeeping contract",
            "assumptions": [
                {"statement": "Shop owners spend more than 3 hours a week on bookkeeping",
                 "category": "desirability", "risk": "high", "rationale": "They may already use tools"},
                {"statement": "Shop owners will pay at least 30 dollars a month for outsourced bookkeeping",
                 "category": "viability", "risk": "critical", "rationale": "Small shops are price-sensitive"},
                {"statement": "Owners trust a vetted stranger with their financial data",
                 "category": "desirability", "risk": "critical", "rationale": "Trust barrier"},
                {"statement": "Enough qualified freelance bookkeepers want this work",
                 "category": "feasibility", "risk": "medium", "rationale": "Supply side may be thin"},
                {"statement": "Existing platforms don't already serve this niche well",
                 "category": "market", "risk": "high", "rationale": "Big freelance platforms exist"},
            ],
        }
    if purpose == "queries":
        ids = re.findall(r"^(A\d+):", user, flags=re.M)
        return {"assumptions": [{"id": i, "queries": [f"{i} evidence for", f"{i} evidence against"]}
                                for i in ids],
                "competitor_queries": ["bookkeeping marketplace small business", "freelance bookkeeper platform"]}
    if purpose == "evidence":
        sids = re.findall(r"^\[(S\d+)\]", user, flags=re.M)
        aid = int(re.search(r"Assumption A(\d+)", user).group(1)) if "Assumption A" in user else 1
        if not sids:
            return {"evidence": []}
        q, stance, strength = QUOTES[(aid - 1) % len(QUOTES)]
        items = [{"source_id": sids[0], "quote": q, "stance": stance, "strength": strength,
                  "reasoning": "Canned offline evidence."}]
        if len(sids) > 1:
            items.append({"source_id": sids[1], "quote": "a paraphrase that is not in the page at all",
                          "stance": "supports", "strength": 2, "reasoning": "Deliberately unverifiable."})
        return {"evidence": items}
    if purpose == "competitors":
        urls = re.findall(r"\| (https?://\S+) \|", user)
        return {"competitors": [
            {"name": "General freelance platform", "url": urls[0] if urls else None,
             "what_they_do": "Freelancers of every kind", "how_idea_differs": "Vetted, bookkeeping only"},
            {"name": "Accounting software", "url": "https://not-in-results.example",
             "what_they_do": "Do-it-yourself bookkeeping", "how_idea_differs": "Done for you"},
        ]}
    if purpose.startswith("review:"):
        role = purpose.split(":", 1)[1]
        score = {"Skeptic": 3, "Champion": 8, "Customer": 5, "Investor": 4}.get(role, 5)
        return {"score": score, "summary": f"{role}'s canned view.",
                "claims": [{"text": "Owners lose real time on books.", "evidence_ids": ["E1"]},
                           {"text": "Pure opinion without evidence.", "evidence_ids": []},
                           {"text": "Cites an id that does not exist.", "evidence_ids": ["E999"]}],
                "biggest_risk": "Price sensitivity of small shops.",
                "question_for_founder": "Who exactly pays 30 dollars a month, and how do you know?"}
    if purpose == "personas:r1":
        intents = ["yes", "maybe", "no", "maybe", "no", "yes"]
        return {"personas": [
            {"name": f"Persona{i}", "segment": "small shop", "profile": "Runs a shop",
             "current_solution": "Spreadsheet", "reaction": "Hmm.", "intent": intents[i],
             "max_price": "20 USD", "objection": "Trust"} for i in range(6)]}
    if purpose == "personas:r2":
        intents = ["yes", "yes", "no", "maybe", "no", "yes"]
        return {"personas": [{"name": f"Persona{i}", "reaction": "After hearing others…",
                              "intent": intents[i], "changed": i == 1, "why_changed": "Peer said it saved time"}
                             for i in range(6)]}
    if purpose == "challenge":
        return {"response": "Fair point: the price evidence comes from very small shops only.",
                "outcome": "partly", "evidence_ids": ["E2"], "suggested_status": "unsure"}
    if purpose == "test_plan":
        return {"hypothesis": "We believe shops will prepay for a bookkeeping pilot.",
                "method": "Pre-sale message to 20 shop owners",
                "steps": ["List 20 shops", "Send the offer", "Count deposits"],
                "metric": "Deposits paid", "pass_threshold": "≥ 3 of 20 pay a deposit",
                "kill_threshold": "0 of 20", "cost_estimate": "0 USD", "duration_hours": 48}
    raise ValueError(f"fake LLM has no answer for {purpose}")
