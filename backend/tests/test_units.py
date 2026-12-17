import pytest

from app.llm import extract_json
from app.research import best_excerpt, html_to_text, quote_in_source
from app.schemas import Assumption, Evidence, Idea, Persona, PersonaRound, Review, Run
from app.verdict import compute


def make_run(evidence, risks=("critical", "high"), reviews=(6, 6), intents=("yes", "maybe")):
    run = Run(id="t", workspace="w" * 8, idea=Idea(raw="x" * 30))
    run.assumptions = [Assumption(id=f"A{i}", statement=f"assumption {i}", risk=r)
                       for i, r in enumerate(risks, 1)]
    run.evidence = [Evidence(id=f"E{i}", assumption_id=a, source_id="S1", quote="q" * 20,
                             stance=s, strength=w, quote_verified=True)
                    for i, (a, s, w) in enumerate(evidence, 1)]
    run.reviews = [Review(role=f"R{i}", score=s) for i, s in enumerate(reviews)]
    run.personas = [Persona(name=f"P{i}", round1=PersonaRound(intent=x)) for i, x in enumerate(intents)]
    return run


def test_contradicted_critical_assumption_forces_pivot():
    run = make_run([("A1", "contradicts", 3), ("A1", "contradicts", 3), ("A2", "supports", 3)],
                   reviews=(10, 10), intents=("yes", "yes"))
    v = compute(run)
    assert v.label == "PIVOT"
    assert v.assumption_scores[0].support <= -0.3


def test_critical_assumption_without_evidence_caps_at_test_first():
    run = make_run([("A2", "supports", 3)] * 4, reviews=(10, 10), intents=("yes", "yes"))
    v = compute(run)
    assert v.label in ("TEST FIRST", "RETHINK")
    assert any("too little evidence" in r for r in v.reasons)


def test_strong_evidence_gives_go():
    run = make_run([("A1", "supports", 3)] * 4 + [("A2", "supports", 3)] * 4,
                   reviews=(8, 8), intents=("yes", "yes"))
    assert compute(run).label == "GO"


def test_doubted_evidence_is_excluded_and_verdict_is_deterministic():
    run = make_run([("A1", "supports", 3)] * 3 + [("A2", "supports", 3)] * 3)
    before = compute(run)
    for e in run.evidence:
        e.founder_trust = "doubted"
    after = compute(run)
    assert after.evidence_score < before.evidence_score
    assert all(s.coverage == 0 for s in after.assumption_scores)
    assert compute(run) == after


def test_unverified_quotes_count_less():
    run = make_run([("A1", "supports", 3)] * 2)
    verified = compute(run).assumption_scores[0].support
    for e in run.evidence:
        e.quote_verified = False
    assert compute(run).assumption_scores[0].support < verified


def test_founder_override_needs_no_evidence():
    run = make_run([])
    run.assumptions[0].founder_status = "validated"
    score = compute(run).assumption_scores[0]
    assert score.basis == "founder_override" and score.support == 0.8


def test_quote_check_accepts_real_and_rejects_invented():
    page = "A survey of 400 shops found that 62 percent of owners spend more than four hours a week."
    assert quote_in_source("62 percent of owners spend more than four hours a week", page)
    assert quote_in_source("“62 percent of owners spend more than four hours a week.”", page)
    assert not quote_in_source("90 percent of owners love spreadsheets and never pay", page)
    assert not quote_in_source("short", page)
    assert quote_in_source("A survey of 400 shops found... more than four hours a week", page)
    assert not quote_in_source("A survey of 400 shops found... owners hate every accounting app", page)


def test_extract_json_handles_fences_and_prose():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Sure! Here it is: {"a": {"b": 2}} hope it helps') == {"a": {"b": 2}}
    assert extract_json('<think>hmm {"x":0}</think>{"a": 3}') == {"a": 3}
    with pytest.raises(ValueError):
        extract_json("no json here")


def test_html_to_text_drops_chrome_and_excerpt_focuses():
    html = ("<html><nav>Menu Home About</nav><script>var x=1</script><p>" + "Bookkeeping takes owners "
            "many hours every single week according to the survey. " * 2 + "</p><footer>© 2026</footer></html>")
    text = html_to_text(html)
    assert "Menu" not in text and "var x" not in text and "Bookkeeping" in text
    long = "\n".join(["unrelated paragraph about cooking pasta and sauces at home " * 3] * 20
                     + ["bookkeeping hours invoices owners survey " * 3])
    assert "bookkeeping" in best_excerpt(long, "bookkeeping hours owners", 600)


def test_excerpt_keeps_long_single_paragraph():
    # An abstract is one paragraph longer than the budget; it must not vanish.
    abstract = ("Background sentence about healthcare systems in general. " * 12
                + "The no-show rate across outpatient clinics was 23 percent in the study. "
                + "Closing sentence about further research. " * 12)
    out = best_excerpt(abstract, "no-show rate outpatient clinics", 600)
    assert "23 percent" in out and 100 < len(out) <= 600
