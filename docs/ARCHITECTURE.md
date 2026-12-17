# Architecture

```mermaid
flowchart TD
    F([Founder]) -->|idea, typed or spoken| UI[React app<br/>Vite + TypeScript]
    UI <-->|JSON over HTTP, polling| API[FastAPI backend]

    subgraph Agent["Validation agent (backend/app/pipeline.py)"]
        direction TB
        S1[1 · Frame<br/>idea → 5 riskiest assumptions] --> H1{{✋ Checkpoint 1<br/>founder edits assumptions<br/>+ records prediction}}
        H1 --> S2[2 · Research<br/>queries for AND against<br/>→ search → read pages → extract quotes]
        S2 --> V[Quote check in code<br/>quote must appear in the page]
        V --> S3[3 · Debate<br/>Skeptic · Champion · Customer · Investor<br/>claims must cite evidence ids]
        S3 --> S4[4 · Simulate<br/>6 synthetic customers, 2 rounds]
        S4 --> H2{{✋ Checkpoint 2<br/>trust / doubt evidence<br/>override assumptions · answer reviewers<br/>challenge the agent}}
        H2 --> S5[5 · Verdict computed in code<br/>+ 48-hour test drafted by model]
        S5 --> H3{{✋ Checkpoint 3<br/>founder decides, justifies,<br/>sets pass / kill thresholds}}
    end

    API --> Agent
    S2 -->|search| SE[(Tavily free tier<br/>or DuckDuckGo)]
    S2 -->|studies| OA[(OpenAlex<br/>research papers, free)]
    S2 -->|HTTP GET, public hosts only| WEB[(Web pages)]
    Agent -->|chat completions| LLM[LLM router]
    LLM -->|1st| G[Groq free tier<br/>GPT-OSS 120B · Qwen 3.8 27B · GPT-OSS 20B]
    LLM -->|fallback| GM[Google AI Studio free tier<br/>Gemini 2.5 Flash / Flash-Lite]
    UI -->|voice| W[Groq Whisper<br/>speech to text]
    Agent --> DB[(Supabase Postgres or SQLite<br/>one JSON document per run)]
    H3 --> R[Report<br/>Markdown · PDF · time saved · tokens]
```

## Design choices

**A fixed pipeline, not a free-roaming agent.** Validation has a known shape, so the agent follows it. Every stage is timed,
logged to the founder's screen ("What the agent did") and saved; a failed stage can be retried without redoing the others.
This makes runs reproducible and cheap: 16 model calls and about 20,000 tokens per run (measured).

**Research mixes the web and papers.** For niche local markets, web search returns mostly vendors' sales pages,
which hold no evidence. So each assumption gets three queries (broad data, market-specific, *against*), results
are taken from every query in turn and ranked by relevance with one page per site, and the two most relevant
research-paper abstracts from OpenAlex are added. The extraction step may use indirect evidence (a national
statistic, a nearby market) but must say so and lower its strength.

**Models do language; code does judgment.** Models frame assumptions, write queries, extract quotes, argue and draft the test.
Code checks quotes, drops citations to evidence that doesn't exist, drops competitor links that weren't in the search
results, and computes the verdict.

**The verdict formula** ([verdict.py](../backend/app/verdict.py)):

- Each piece of evidence has a sign (supports +1, contradicts −1, neutral 0) and a weight:
  `strength (1–3) × founder trust (trusted 1, not judged 0.7, doubted 0) × (0.4 if the quote wasn't found on the page)`.
- `support(A) = Σ sign·weight / (Σ weight + 2)`. The `+2` keeps thin evidence near "unknown".
- A founder override ("I know it is true/false", with a reason) sets support to ±0.8.
- Evidence score = mean of `(support+1)/2`, weighted by risk (critical 3, high 2, medium 1).
- Overall = 55% evidence + 25% reviewers + 20% synthetic customers.
- A critical assumption with support ≤ −0.3 forces **PIVOT**. Critical assumptions with little evidence cap the result at
  **TEST FIRST**. Otherwise ≥ 68 → **GO**, ≥ 45 → **TEST FIRST**, below → **RETHINK**.

**Reliability**

| Failure | Handling |
|---|---|
| Model rate-limited (429) | Waits if the provider says it's short, otherwise next model, then next provider |
| Model retired or renamed | Provider's model list is read and cached; the first preferred model it serves is used |
| Invalid JSON / wrong shape | One repair round with the error shown to the model, then Pydantic validation; lenient normalisers for drift like "Critical" or "8/10" |
| Model rejects JSON mode | Retried without the optional parameters |
| Search blocked or empty | Run continues; the founder is told; scores stay near "unknown" instead of guessing |
| Page unreadable, huge, PDF, private IP | Skipped (size cap, content-type check, SSRF guard); the search snippet is used instead |
| Invented quote | Flagged on screen, down-weighted to 40% |
| Server restart mid-run | Interrupted runs are marked retryable at startup |
| Serverless host cuts a request off | A lease in the database expires and the browser asks again; the stage is redone, never run twice at once |
| A stage fails | Founder sees the error in plain words and a Retry button that resumes from that stage |
| Shared quota abuse | Per-IP hourly limits; visitors can bring their own free key (kept in their browser only) |

**Frugality.** Page text is cut to the paragraphs most related to each assumption (about 1,700 characters per source, 4
sources per assumption), reasoning effort is set low for extraction tasks, and at most 3 model calls run at once to stay within
free-tier per-minute limits.
