# AI Disclosure Statement

## Models and services used by the agent at runtime

Every runtime model is open-weight or on a provider's **free tier**. No paid credits or subscriptions are used. Each run's
exact calls and tokens per model are shown in the app ("What the agent did") and at the end of every exported report.

| Model / service | Provider · plan | Role in the agent | Calls per run |
|---|---|---|---|
| `openai/gpt-oss-120b` (open-weight, Apache 2.0) | Groq · free tier | Main model: framing, search queries, evidence extraction, competitors, 4 reviewers, synthetic customers, 48-hour test, challenges | ≈ 12–13 of 16 (+1 per challenge) |
| `qwen/qwen3.8-27b`, `openai/gpt-oss-20b` (open-weight) | Groq · free tier | Automatic backups when the main model is rate-limited | ≈ 1–3 |
| `gemini-2.5-flash`, `gemini-2.5-flash-lite` | Google AI Studio · free tier | Backup provider when Groq is rate-limited or down | ≈ 0–1 |
| `whisper-large-v3-turbo` (open-weight) | Groq · free tier | Speech to text for voice input | 1 per recording |
| Browser speech synthesis | The user's browser (built in) | Reads the verdict aloud | 0 API calls |
| DuckDuckGo search (`ddgs` library) | Free, no key | Web search | ≈ 17 searches |
| Tavily search (optional) | Free tier, 1,000 searches a month | Better web search if a key is set | ≈ 17 searches |
| OpenAlex (research papers) | Free, no key | Study abstracts with statistics for each assumption | 5 searches |

The exact model used depends on what the provider serves on the day: the app reads each provider's model list and picks
the first available model from the preference lists above (configurable in `.env`).

## Measured usage per run

Measured on three live runs (December 17, 2026), each with one founder challenge:

| | Run 1 (clinic booking, Pakistan) | Run 2 (career portfolios, Europe) | Run 3 (clinic booking, final version) |
|---|---|---|---|
| Model calls | 15 | 16 | 16 |
| Tokens (in + out) | 19,285 | 19,327 | 22,989 |
| Web + paper searches | 17 | 22 | 22 |
| Backup-model switches | 3 | 3 | 4 |
| Agent time | 76 s | 85 s | 84 s |
| Cost | 0 | 0 | 0 |

Per stage: frame 1 call, queries 1, evidence 5 (one per assumption), competitors 1, reviewers 4,
synthetic customers 2, 48-hour test 1; each challenge adds 1 call (≈ 3,000 tokens).
Every run's own numbers are shown on its screen and in its exported report.

## AI-assisted building (declared as required by the rules)

- The code and documentation were written with the help of **Claude Code** (Anthropic's coding assistant, model Claude
  Opus 5.5). The team designed the product, made the decisions and reviewed and tested the code. Claude is **not** used by
  the agent at runtime.
- Open-source libraries: FastAPI, Pydantic, httpx, BeautifulSoup, ddgs, uvicorn (backend); React, Vite, marked, DOMPurify
  (frontend). Fonts: Schibsted Grotesk, Public Sans, IBM Plex Mono (Google Fonts, OFL).
- Prior work: some concepts (several reviewer personas, simulated customers, a verdict computed in code) were explored by
  a team member in an earlier personal prototype. Proofline is a new codebase written from scratch during the submission
  period; no code was reused.

## Secrets

No API keys are committed to the repository, the video or any export. Keys live in an untracked `.env` file or the host's
secret settings. Keys a visitor enters in Settings stay in their browser's local storage and are sent only as request
headers; the server never stores them.
