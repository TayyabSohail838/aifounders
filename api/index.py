"""Vercel entry point: exposes the FastAPI app from backend/app as one function.
vercel.json sends every /api/* request here; the static frontend is served by
Vercel from frontend/dist."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.main import app  # noqa: E402,F401
