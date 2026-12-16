# Responsible AI

## Data used

- **The founder's idea text** and their checkpoint inputs (edits, judgments, answers, decision). Sent to the model provider
  (Groq, or Google as backup) to generate the analysis.
- **Public web pages** found by search. Only public hosts are fetched (private, loopback and link-local addresses are
  blocked), with a size cap, and only HTML. Only short excerpts are kept with the run.
- **Voice recordings**, if the founder uses the mic: sent to Groq Whisper for transcription and not stored by Proofline.
- No accounts, emails or personal data are collected. A random workspace id in the browser groups a person's runs.

## Privacy

- Runs are stored in a SQLite database on the server. Anyone with a run's link can view it (the id is random and
  unguessable); only the browser that created it can change it. Runs can be deleted from the API.
- Visitor API keys stay in the browser and are never saved on the server.
- **Do not paste confidential information** (unreleased financials, customer personal data) into the idea. Free-tier model
  providers may process inputs under their own terms (see Groq's and Google AI Studio's free-tier terms).

## Known limitations and failure cases

| Limitation | Effect | Mitigation |
|---|---|---|
| Web search is shallow (a few results per query, snippets for unreadable pages) | Can miss key evidence, especially non-English or paywalled sources | Coverage is shown; thin evidence keeps scores near "unknown"; founder can override with what they know |
| Search results skew toward English, US/EU and SEO content | Evidence may not fit the founder's market (e.g. Pakistan) | Market field steers queries; founder is prompted to doubt off-market evidence |
| Models can misread a source or mislabel its stance | Wrong support/contradict signal | Quote shown with the page text it came from; founder can doubt it; quote check catches invented text |
| Quote check accepts small edits (85% contiguous match) | A lightly altered quote could pass | The source page and excerpt are one click away |
| Synthetic customers reflect the model's stereotypes, not real people | Can be over-positive or caricatured | Labelled as simulation everywhere, weighted 20%, a warning appears when they are much more positive than the evidence |
| Reviewer scores are model opinions | Can be noisy | Weighted 25%; reviewers who cite no evidence count half |
| Free-tier rate limits | A run can pause or fail at busy times | Backup models and providers, clear error and Retry, bring-your-own free key |
| Baseline "time by hand" is an estimate | Time saved can be over- or under-stated | Estimates are written down and visible in the app; measured times are real |

## Bias

The agent can inherit biases from models (e.g. assumptions about who customers are, which markets are "small") and from
search engines (what ranks). The design does not claim to remove them. It makes them visible and contestable: every claim
points to a source or is labelled as opinion, and the founder judges each piece of evidence and can challenge any claim.

## Intended use

A thinking aid for the first hours of validating an idea. **Not** for investment decisions, legal, medical or financial advice,
or as proof of demand. The output always ends with a test to run with real people.
