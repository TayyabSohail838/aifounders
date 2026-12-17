# Proofline

**Check the idea before you build it.** Proofline is an AI agent that does a founder's first round of idea validation: it
turns a raw idea into the assumptions it depends on, searches the web for evidence **for and against** each one, has four
reviewers argue over it, simulates customer reactions, and drafts the cheapest 48-hour test. It never decides for you.
At three checkpoints, the founder edits, judges, challenges and makes the call.

Built for the **AI Agents for Founders Challenge — HETIC 2026**. Runs only on free models.

| | |
|---|---|
| Task automated | Desk research and critique of a new startup idea (customer, market, money, delivery) |
| Time | ≈ 5 h 45 min by hand → about 1.5 min of agent work + about 10 min of founder review ([report](docs/TIME_SAVED.md)) |
| Human checkpoints | 3: edit assumptions + predict, judge evidence + challenge, decide + set kill criteria ([why](docs/HUMAN_JUDGMENT.md)) |
| Models | Groq free tier (open-weight GPT-OSS 120B, Qwen, Whisper), Gemini free tier as backup ([disclosure](docs/AI_DISCLOSURE.md)) |
| Research | DuckDuckGo or Tavily web search + OpenAlex research papers, all free |
| Cost per run | 0 |

## How it works

```
idea ─▶ frame (5 riskiest assumptions)
     ─▶ ✋ 1. founder edits assumptions and records a prediction before seeing evidence
     ─▶ research: web search for/against each assumption + research papers (OpenAlex) → read → extract quotes → code checks each quote is really on the page
     ─▶ debate: Skeptic, Champion, Customer, Investor (claims must cite evidence ids, otherwise shown as "opinion")
     ─▶ simulate: 6 synthetic customers, 2 rounds (they hear each other), clearly labelled as not evidence
     ─▶ ✋ 2. founder trusts/doubts each piece of evidence, overrules assumptions, answers reviewers, challenges the agent
     ─▶ verdict computed in code from the founder-judged evidence (GO / TEST FIRST / PIVOT / RETHINK) + 48-hour test
     ─▶ ✋ 3. founder decides, explains why, and sets pass/kill thresholds before running the test
     ─▶ report (Markdown / PDF) with every source, judgment, decision, time and token count
```

Diagram and design notes: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

What makes it trustworthy:

- **The verdict is a formula, not a model's opinion.** It can't be talked into "yes", it's the same for the same inputs, and the
  formula is shown on screen ([backend/app/verdict.py](backend/app/verdict.py)).
- **Quotes are verified by code.** If the model's quote isn't on the page it was shown, it's flagged and counts at 40%.
- **Reviewers must cite.** Claims without valid evidence ids are shown as "opinion"; a reviewer who cites nothing counts half.
- **Pre-commitment.** The founder predicts the outcome before seeing evidence, and sets kill criteria before running the test.
- **Pushback, not flattery.** The challenge feature tells the model to concede or defend with evidence, never to just agree.

## Try it

- **Hosted demo:** _add the deployed link here_. A finished sample check is on the home page and needs no key.
- If the shared free quota is busy, open **Settings** and paste your own free [Groq key](https://console.groq.com/keys). It stays
  in your browser.

## Run it locally (about 5 minutes)

Needs Python 3.12+ with [uv](https://docs.astral.sh/uv/), and Node 20+.

```bash
git clone <this repo> proofline && cd proofline
cp .env.example .env          # add GROQ_API_KEY (free) and, optionally, GEMINI_API_KEY (free)

# backend
cd backend
uv sync
uv run uvicorn app.main:app --port 8000

# frontend (second terminal)
cd frontend
npm install
npm run dev                   # http://localhost:5173 (proxies /api to :8000)
```

Or build once and let the backend serve everything: `cd frontend && npm run build`, then open http://localhost:8000.

No key at all? `LLM_MODE=fake uv run uvicorn app.main:app` runs the whole flow on canned offline answers (for trying the
interface only; the answers are not analysis).

Tests: `cd backend && uv run pytest` (unit tests for the verdict formula, quote checking and JSON repair, plus an end-to-end
run through the API).

## Deploy for free

### Vercel + Supabase (the hosted demo)

Vercel serves the built frontend and runs the backend as one Python function
([api/index.py](api/index.py), [vercel.json](vercel.json)). Runs are stored in Supabase Postgres.

1. **Supabase:** create a free project. Open SQL Editor and run [supabase/schema.sql](supabase/schema.sql).
   From Project Settings → API keys, copy the project URL and the **secret** (service_role) key.
2. **Vercel:** Add New → Project → import this repo. Leave the framework as "Other"; `vercel.json` sets the build.
3. Add environment variables: `GROQ_API_KEY`, `GEMINI_API_KEY`, `SUPABASE_URL`, `SUPABASE_SECRET_KEY`. Deploy.

How it works without background jobs: serverless functions stop once they answer, so each stage runs *inside* a request.
The browser calls `POST /api/runs/{id}/advance` and polls `GET /api/runs/{id}` at the same time to show progress
(every log line is saved to Supabase as it happens). A lease column makes sure only one request works on a run; if
the host cuts a request off, the lease expires and the stage is run again. The longest stage takes about 80 s; the
function limit is 300 s.

### One container (Hugging Face Spaces, Render)

The [Dockerfile](Dockerfile) builds one container (backend + built frontend). Stages run in the background and runs
are stored in SQLite (or in Supabase, if those two variables are set).

- **Hugging Face Spaces:** New Space → Docker → push this repo → add `GROQ_API_KEY` and `GEMINI_API_KEY` as Space secrets.
  Port 7860 is already set.
- **Render:** New Web Service → this repo → Docker → add the same environment variables.

On free hosts the disk may reset on restart; the sample check is reloaded from [backend/demo](backend/demo) every start.

## Repository

```
backend/app/
  pipeline.py   the agent: stages, checkpoints, retry
  llm.py        one client for Groq + Gemini (OpenAI-compatible), model discovery, fallback, JSON repair, usage accounting
  research.py   search (Tavily or DuckDuckGo), page reading with SSRF guard, excerpting, quote verification
  verdict.py    the deterministic verdict
  prompts.py    every prompt, in one file
  timesaved.py  manual-time baseline and measured times
  report.py     Markdown export
  main.py       HTTP API, rate limits, serves the frontend
frontend/src/   React + TypeScript (Vite); steps.tsx holds the three checkpoints
docs/           architecture, AI disclosure, time saved, human judgment, responsible AI
```

## Documentation for the jury

- [Architecture](docs/ARCHITECTURE.md)
- [AI Disclosure Statement](docs/AI_DISCLOSURE.md)
- [Time-Saved Report](docs/TIME_SAVED.md)
- [Human Judgment](docs/HUMAN_JUDGMENT.md)
- [Responsible AI](docs/RESPONSIBLE_AI.md)

## License

MIT. See [LICENSE](LICENSE).
