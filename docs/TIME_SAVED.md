# Time-Saved Report

## The task

First-pass validation of a new startup idea: work out what must be true, look for evidence for and against it, check what
already exists, get critical feedback from several angles, anticipate customer objections, and decide what to test first.
Founders usually either skip this (and build something nobody pays for) or spend most of a day on it.

## Before: by hand

These estimates are for a solo founder doing careful desk research with a search engine and a document. They are written in
[backend/app/timesaved.py](../backend/app/timesaved.py) and shown in the app, so anyone can challenge them.

| Step | Minutes |
|---|---|
| Turn the idea into explicit, testable assumptions | 30 |
| Desk research per assumption: search, read, note sources (25 min × 5 assumptions) | 125 |
| Find and compare existing alternatives | 45 |
| Write a critique from 4 viewpoints (skeptic, champion, customer, investor) | 60 |
| Draft customer personas, guess their objections and price | 45 |
| Weigh it all, decide, design a cheap 48-hour test | 40 |
| **Total** | **345 min ≈ 5 h 45 min** |

## After: with Proofline

Measured by the app on every run: wall-clock time of each agent stage, plus the time the founder spends at each checkpoint
(capped at 45 minutes per checkpoint so a tab left open doesn't count).

| | Typical run |
|---|---|
| Agent time (framing + research + debate + simulation + verdict), measured on live runs | 76–85 s |
| Founder time at the three checkpoints | 8–15 min |
| **Total** | **≈ 10–17 min** |
| **Saved** | **≈ 5 h 30 min per idea (about 95%)** |

Agent times are measured (three live runs on December 17, 2026, see the AI disclosure). Founder time depends on how
carefully they review; the app measures it on every run and shows it in the report.

## What is not claimed

- The agent does **not** replace talking to customers. It replaces the desk research before it, and it ends by prescribing a
  48-hour test with real people.
- Synthetic customers are not counted as research time saved against real interviews; they replace guessing about
  personas, which is what founders do by hand at this stage.
- The founder's review time is counted as time spent, not hidden.
