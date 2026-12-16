"""A read-only sample run, so judges can explore a full result instantly,
even when the shared free quota is busy.

Create it from a real run with:  uv run python -m app.demo <run_id>
"""

from __future__ import annotations

import sys
from pathlib import Path

from . import store
from .schemas import Run

SAMPLE = Path(__file__).resolve().parent.parent / "demo" / "sample_run.json"
DEMO_ID = "sample-run"


def ensure_demo_run() -> None:
    if not SAMPLE.exists():
        return
    run = Run.model_validate_json(SAMPLE.read_text(encoding="utf-8"))
    run.id, run.workspace, run.demo = DEMO_ID, "demo", True
    store.save(run)


def snapshot(run_id: str) -> None:
    run = store.get(run_id)
    if not run:
        raise SystemExit(f"No run {run_id}")
    if run.status != "decided":
        raise SystemExit("Finish the run (make the decision) before saving it as the sample.")
    run.id, run.workspace, run.demo = DEMO_ID, "demo", True
    SAMPLE.parent.mkdir(exist_ok=True)
    SAMPLE.write_text(run.model_dump_json(indent=1), encoding="utf-8")
    print(f"Saved {SAMPLE}")


if __name__ == "__main__":
    snapshot(sys.argv[1])
