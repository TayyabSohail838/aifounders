# Human Judgment

Proofline is built on one rule: **the agent gathers and organises, the founder judges and decides.** The agent never takes an
external action and never makes the final call.

## What the agent does, what the human decides

| Step | Agent does | Founder decides | Why it is the founder's call |
|---|---|---|---|
| 1. Frame | Proposes the 5 riskiest assumptions, with why each might be false | ✋ Edits, removes, adds assumptions and sets their risk. **Records a prediction** (verdict + confidence) before seeing any evidence | Only the founder knows the market, the team and what they actually plan to build. The prediction guards against anchoring: at the end the founder sees their gut call next to the evidence |
| 2. Research | Searches for evidence **for and against**, extracts quotes, rates strength, checks each quote is really on the page | ✋ Trusts or doubts each piece of evidence, reads the page text the agent saw, overrides an assumption with firsthand knowledge (a written reason is required) | Web evidence is often off-market, outdated or marketing copy. The founder can tell; the model can't |
| 3. Debate | Four reviewers argue; each claim cites evidence or is labelled "opinion"; each reviewer asks one hard question | ✋ Answers the reviewers' questions; challenges any claim, source or assumption | Answering "who exactly pays, and how do you know?" is the thinking the founder must do, not delegate |
| 4. Challenge | Must concede or defend with evidence ids; is instructed never to agree just to please | ✋ Decides whether to apply the agent's suggested change (never applied automatically) | Keeps the founder in an argument, not a conversation with a yes-machine |
| 5. Verdict | Computes a recommendation **in code** from the founder-judged evidence, shows the formula; drafts a 48-hour test | ✋ Chooses Go / Test first / Pivot / Stop, **must explain why**, and sets pass/kill thresholds **before** running the test | The decision carries the founder's time and money. Pre-set kill criteria stop the result from being argued away later |

## How the design strengthens critical thinking instead of replacing it

- **Prediction before evidence**, compared side by side at the end.
- **Disconfirming evidence by design**: one query per assumption looks for reasons it fails; the extraction prompt prefers
  contradicting evidence when it exists.
- **Visible uncertainty**: thin evidence stays near "unknown", invented quotes are flagged, opinions are labelled.
- **The founder's judgments change the score** immediately (the proof line and confidence move as evidence is trusted or
  doubted), so judging evidence matters.
- **Disagreeing is allowed and recorded**: if the founder decides against the agent, the app says that's their call and asks
  what they know that the evidence doesn't.
- **Synthetic customers are labelled as simulations** everywhere and count for only 20% of the score.
