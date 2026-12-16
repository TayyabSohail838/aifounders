import { useMemo, useRef, useState } from 'react'
import { api } from './api'
import { fmtDuration, Mic, ProofLine, speak, TimeMeter } from './components'
import type { Assumption, Evidence, Run, RunView, VerdictLabel } from './types'

type Update = (v: RunView) => void
const VERDICTS: VerdictLabel[] = ['GO', 'TEST FIRST', 'PIVOT', 'RETHINK']
const VERDICT_HELP: Record<VerdictLabel, string> = {
  GO: 'Build the smallest version',
  'TEST FIRST': 'Promising, prove it first',
  PIVOT: 'A core assumption fails',
  RETHINK: 'The case is weak',
}
const STRENGTH = ['', 'anecdote / opinion', 'credible article', 'data or primary source']

// Same formula as backend/app/verdict.py, so the score moves as you judge.
const TRUST: Record<string, number> = { trusted: 1, doubted: 0, none: 0.7 }
export function previewSupport(a: Assumption, evidence: Evidence[], status: string | null, trust: Record<string, string>) {
  if (status === 'validated') return 0.8
  if (status === 'invalidated') return -0.8
  let num = 0
  let den = 0
  for (const e of evidence) {
    if (e.assumption_id !== a.id) continue
    const w = e.strength * TRUST[trust[e.id] ?? 'none'] * (e.quote_verified ? 1 : 0.4)
    num += (e.stance === 'supports' ? 1 : e.stance === 'contradicts' ? -1 : 0) * w
    den += w
  }
  return num / (den + 2)
}

// ───────────────────────── busy ─────────────────────────

export function WorkingStep({ run }: { run: Run }) {
  const latest = [...run.events].reverse().find((e) => e.stage === run.status)
  const fallback: Record<string, string> = {
    framing: 'Reading your idea and looking for the assumptions it rests on.',
    researching: 'Writing search queries for and against each assumption.',
    debating: 'Four reviewers are reading the evidence.',
    simulating: 'Simulating synthetic customers.',
    finalizing: 'Computing the verdict from your judgments and drafting a 48-hour test.',
  }
  const counts = [
    run.assumptions.length && `${run.assumptions.length} assumptions`,
    run.sources.length && `${run.sources.length} sources`,
    run.evidence.length && `${run.evidence.length} evidence items`,
    run.reviews.length && `${run.reviews.length} reviews`,
    run.personas.length && `${run.personas.length} synthetic customers`,
  ].filter(Boolean)
  return (
    <div className="card working" aria-busy="true">
      <div className="working-line" />
      <p className="latest">{latest?.message ?? fallback[run.status] ?? 'Working…'}</p>
      {counts.length > 0 && <p className="small muted mono">{counts.join(' · ')}</p>}
      <p className="small muted">
        This usually takes 1 to 3 minutes. You can leave this page open; the steps are saved as they finish.
      </p>
    </div>
  )
}

// ─────────────────────── checkpoint 1 ───────────────────────

export function AssumptionsStep({ view, readOnly, onUpdate }: { view: RunView; readOnly: boolean; onUpdate: Update }) {
  const { run } = view
  const [items, setItems] = useState(run.assumptions.map((a) => ({ ...a })))
  const [prediction, setPrediction] = useState({ expected_verdict: '' as VerdictLabel | '', confidence: 60, note: '' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const set = (i: number, patch: Partial<Assumption>) => setItems((xs) => xs.map((x, j) => (j === i ? { ...x, ...patch } : x)))

  async function submit() {
    setError('')
    if (!prediction.expected_verdict) {
      setError('Record your prediction first. It takes 10 seconds and shows you later whether the evidence changed your mind.')
      return
    }
    setBusy(true)
    try {
      onUpdate(
        await api.approve(run.id, {
          assumptions: items.filter((a) => a.statement.trim()).map(({ id, statement, category, risk }) => ({ id, statement, category, risk })),
          prediction,
        }),
      )
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  return (
    <section className="yourcall pad stack">
      <span className="yourcall-label">Your call · 1 of 3</span>
      <h3>Are these the assumptions that could kill the idea?</h3>
      <p className="muted">
        The agent will look for evidence for and against each one. Rewrite anything that's vague, remove what doesn't matter, add what
        it missed. You know your market; it doesn't.
      </p>
      {run.idea.customer && (
        <p className="small"><b>Customer:</b> {run.idea.customer} · <b>Makes money by:</b> {run.idea.business_model}</p>
      )}
      <div>
        {items.map((a, i) => (
          <div className="assumption-edit" key={i}>
            <span className="aid">A{i + 1}</span>
            <div>
              <textarea className="textarea" rows={2} style={{ minHeight: '3.2rem' }} value={a.statement} disabled={readOnly}
                aria-label={`Assumption ${i + 1}`} onChange={(e) => set(i, { statement: e.target.value })} />
              <div className="controls">
                <div className="seg" role="group" aria-label="Risk">
                  {(['critical', 'high', 'medium'] as const).map((r) => (
                    <button key={r} type="button" aria-pressed={a.risk === r} disabled={readOnly} onClick={() => set(i, { risk: r })}>{r}</button>
                  ))}
                </div>
                <select className="select" style={{ width: 'auto' }} value={a.category} disabled={readOnly}
                  aria-label="Category" onChange={(e) => set(i, { category: e.target.value as Assumption['category'] })}>
                  <option value="desirability">desirability: do they want it?</option>
                  <option value="viability">viability: will they pay?</option>
                  <option value="feasibility">feasibility: can we deliver?</option>
                  <option value="market">market: is there room?</option>
                </select>
                {!readOnly && items.length > 2 && (
                  <button type="button" className="btn ghost small" onClick={() => setItems((xs) => xs.filter((_, j) => j !== i))}>Remove</button>
                )}
              </div>
              {a.rationale && <p className="why">Why it might be false: {a.rationale}</p>}
            </div>
          </div>
        ))}
        {!readOnly && items.length < 7 && (
          <button type="button" className="btn line small" style={{ marginTop: '0.5rem' }}
            onClick={() => setItems((xs) => [...xs, { id: '', statement: '', category: 'desirability', risk: 'high', rationale: '', origin: 'founder', queries: [], founder_status: null, founder_note: '' }])}>
            Add an assumption
          </button>
        )}
      </div>

      <div className="prediction stack" style={{ ['--gap' as string]: '0.7rem' }}>
        <h3>Before you see any evidence: what do you expect?</h3>
        <p className="small" style={{ color: 'var(--mark-ink)' }}>
          Writing your gut call down first protects you from simply adopting the agent's answer. You'll see them side by side at the end.
        </p>
        <div className="seg" role="group" aria-label="Your predicted verdict">
          {VERDICTS.map((v) => (
            <button key={v} type="button" disabled={readOnly} aria-pressed={prediction.expected_verdict === v}
              onClick={() => setPrediction({ ...prediction, expected_verdict: v })}>{v}</button>
          ))}
        </div>
        <label className="field">
          <span>How sure are you? <span className="mono">{prediction.confidence}%</span></span>
          <input type="range" className="range" min={0} max={100} step={5} value={prediction.confidence} disabled={readOnly}
            onChange={(e) => setPrediction({ ...prediction, confidence: Number(e.target.value) })} />
        </label>
        <input className="input" placeholder="Why, in a few words (optional)" value={prediction.note} disabled={readOnly} maxLength={500}
          onChange={(e) => setPrediction({ ...prediction, note: e.target.value })} />
      </div>

      {error && <p className="notice" role="alert">{error}</p>}
      {!readOnly && (
        <div className="row">
          <button className="btn mark big" onClick={submit} disabled={busy}>
            {busy ? 'Starting research…' : 'Approve and start research'}
          </button>
          <span className="small muted">Next: about 2 minutes of web research and debate.</span>
        </div>
      )}
    </section>
  )
}

// ─────────────────────── checkpoint 2 ───────────────────────

type Tab = 'evidence' | 'reviewers' | 'customers' | 'competitors'

export function ReviewStep({ view, readOnly, onUpdate, voice }: { view: RunView; readOnly: boolean; onUpdate: Update; voice: boolean }) {
  const { run } = view
  const [trust, setTrust] = useState<Record<string, string>>(
    Object.fromEntries(run.evidence.filter((e) => e.founder_trust).map((e) => [e.id, e.founder_trust as string])),
  )
  const [overrides, setOverrides] = useState<Record<string, { status: string | null; note: string }>>(
    Object.fromEntries(run.assumptions.map((a) => [a.id, { status: a.founder_status, note: a.founder_note }])),
  )
  const [answers, setAnswers] = useState<Record<string, string>>(Object.fromEntries(run.reviews.map((r) => [r.role, r.founder_answer])))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [challengeTarget, setChallengeTarget] = useState('general')
  const challengeRef = useRef<HTMLDivElement>(null)

  const judged = Object.keys(trust).length
  const answered = Object.values(answers).filter((a) => a.trim()).length

  function challenge(target: string) {
    setChallengeTarget(target)
    challengeRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    challengeRef.current?.querySelector('textarea')?.focus({ preventScroll: true })
  }

  async function submit() {
    setError('')
    setBusy(true)
    try {
      const ov = Object.fromEntries(Object.entries(overrides).filter(([, o]) => o.status).map(([k, o]) => [k, o]))
      onUpdate(await api.review(run.id, { trust, overrides: ov, answers }))
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  return (
    <section className="stack">
      {!readOnly && (
        <div className="yourcall pad stack" style={{ ['--gap' as string]: '0.5rem' }}>
          <span className="yourcall-label">Your call · 2 of 3</span>
          <h3>Judge the evidence. Don't take it on trust.</h3>
          <p className="muted">
            Mark each piece as trusted or doubted, overrule an assumption with what you know firsthand, and answer the reviewers. Doubted
            evidence leaves the score; the dots and the score move as you judge.
          </p>
        </div>
      )}
      <Board run={run} trust={trust} setTrust={readOnly ? undefined : setTrust} overrides={overrides}
        setOverrides={readOnly ? undefined : setOverrides} answers={answers} setAnswers={readOnly ? undefined : setAnswers}
        onChallenge={readOnly ? undefined : challenge} />
      <div ref={challengeRef}>
        <ChallengeBox view={view} readOnly={readOnly} onUpdate={onUpdate} target={challengeTarget} setTarget={setChallengeTarget} voice={voice}
          onApply={(aid, status) => setOverrides((o) => ({ ...o, [aid]: { status, note: o[aid]?.note || 'Changed after challenging the agent.' } }))} />
      </div>
      {error && <p className="notice" role="alert">{error}</p>}
      {!readOnly && (
        <div className="submit-bar">
          <span className="small">
            You judged <b>{judged}</b> of {run.evidence.length} evidence items and answered <b>{answered}</b> of {run.reviews.length} questions.
            {judged === 0 && ' Evidence you leave unjudged counts at 70%.'}
          </span>
          <button className="btn mark" onClick={submit} disabled={busy}>{busy ? 'Computing…' : 'Compute the verdict'}</button>
        </div>
      )}
    </section>
  )
}

function Board({
  run, trust, setTrust, overrides, setOverrides, answers, setAnswers, onChallenge,
}: {
  run: Run
  trust: Record<string, string>
  setTrust?: (f: (t: Record<string, string>) => Record<string, string>) => void
  overrides: Record<string, { status: string | null; note: string }>
  setOverrides?: (f: (o: Record<string, { status: string | null; note: string }>) => Record<string, { status: string | null; note: string }>) => void
  answers: Record<string, string>
  setAnswers?: (f: (a: Record<string, string>) => Record<string, string>) => void
  onChallenge?: (target: string) => void
}) {
  const [tab, setTab] = useState<Tab>('evidence')
  const [focus, setFocus] = useState<string | null>(null)
  const [openExcerpt, setOpenExcerpt] = useState<string | null>(null)
  const sources = useMemo(() => Object.fromEntries(run.sources.map((s) => [s.id, s])), [run.sources])

  function jump(eid: string) {
    setTab('evidence')
    setFocus(eid)
    window.setTimeout(() => document.getElementById(`ev-${eid}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 50)
  }

  const tabs: [Tab, string, number][] = [
    ['evidence', 'Evidence', run.evidence.length],
    ['reviewers', 'Reviewers', run.reviews.length],
    ['customers', 'Synthetic customers', run.personas.length],
    ['competitors', 'Competitors', run.competitors.length],
  ]

  return (
    <div>
      <div className="tabs" role="tablist">
        {tabs.map(([key, label, n]) => (
          <button key={key} role="tab" aria-selected={tab === key} onClick={() => setTab(key)}>
            {label}<span className="count">{n}</span>
          </button>
        ))}
      </div>

      {tab === 'evidence' && (
        <div>
          {run.evidence.length === 0 && (
            <p className="notice">No web evidence was found for this idea. The verdict will lean on "unknown"; that is itself a finding: test with real people.</p>
          )}
          {run.assumptions.map((a) => {
            const items = run.evidence.filter((e) => e.assumption_id === a.id).map((e) => ({ ...e, founder_trust: (trust[e.id] ?? null) as Evidence['founder_trust'] }))
            const o = overrides[a.id] ?? { status: null, note: '' }
            const support = previewSupport(a, run.evidence, o.status, trust)
            return (
              <article className="card assumption-block" key={a.id}>
                <header>
                  <span className="aid">{a.id}</span>
                  <div>
                    <p className="statement">{a.statement}</p>
                    <div className="row" style={{ marginTop: '0.35rem', gap: '0.35rem' }}>
                      <span className={`chip ${a.risk === 'critical' ? 'critical' : ''}`}>{a.risk}</span>
                      <span className="chip">{a.category}</span>
                      {a.origin !== 'agent' && <span className="chip human">{a.origin === 'founder' ? 'added by you' : 'edited by you'}</span>}
                    </div>
                  </div>
                  <div className="conf">
                    <b>{Math.round(((support + 1) / 2) * 100)}</b>
                    <span>{o.status && o.status !== 'unsure' ? 'your override' : 'confidence'}</span>
                  </div>
                </header>
                <div style={{ marginTop: '0.9rem' }}>
                  <ProofLine evidence={items} support={support} activeId={focus} onPick={jump} />
                </div>
                <div className="evidence-list">
                  {items.length === 0 && <p className="small muted">No evidence found for this assumption.</p>}
                  {items.map((e) => {
                    const src = sources[e.source_id]
                    return (
                      <div id={`ev-${e.id}`} key={e.id}
                        className={`evidence ${e.stance} ${e.founder_trust === 'doubted' ? 'doubted' : ''} ${focus === e.id ? 'focus' : ''}`}>
                        <div className="bar" />
                        <div className="body">
                          <div className="meta">
                            <span className="mono">{e.id}</span>
                            <span className={`chip ${e.stance === 'supports' ? 'support' : e.stance === 'contradicts' ? 'contra' : ''}`}>{e.stance}</span>
                            <span className="chip">strength {e.strength}/3 · {STRENGTH[e.strength]}</span>
                            {e.quote_verified ? (
                              <span className="chip" title="The quote was found word-for-word in the page text">quote found in page</span>
                            ) : (
                              <span className="chip warn" title="Code could not find this quote in the page. It may be paraphrased or invented.">quote not found in page</span>
                            )}
                            {src && <a href={src.url} target="_blank" rel="noreferrer">{src.domain}</a>}
                          </div>
                          <blockquote>{e.quote}</blockquote>
                          {e.reasoning && <p className="reasoning">{e.reasoning}</p>}
                          {src?.excerpt && (
                            <details open={openExcerpt === e.id} onToggle={(ev) => (ev.currentTarget as HTMLDetailsElement).open && setOpenExcerpt(e.id)}>
                              <summary className="small">What the agent read on this page</summary>
                              <div className="excerpt">{highlight(src.excerpt, e.quote)}</div>
                            </details>
                          )}
                          {(setTrust || e.founder_trust) && (
                            <div className="judge">
                              <div className="seg" role="group" aria-label={`Judge ${e.id}`}>
                                {(['trusted', 'unsure', 'doubted'] as const).map((t) => {
                                  const pressed = t === 'unsure' ? !e.founder_trust : e.founder_trust === t
                                  return (
                                    <button key={t} type="button" aria-pressed={pressed} disabled={!setTrust}
                                      onClick={() => setTrust?.((cur) => {
                                        const next = { ...cur }
                                        if (t === 'unsure') delete next[e.id]
                                        else next[e.id] = t
                                        return next
                                      })}>
                                      {t === 'trusted' ? 'Trust' : t === 'doubted' ? 'Doubt' : 'Not sure'}
                                    </button>
                                  )
                                })}
                              </div>
                              {onChallenge && <button className="btn ghost small" onClick={() => onChallenge(e.id)}>Challenge this</button>}
                            </div>
                          )}
                        </div>
                      </div>
                    )
                  })}
                </div>
                {(setOverrides || o.status) && (
                  <div className="override">
                    <div className="spread">
                      <span className="small"><b>What do you know that the web doesn't?</b></span>
                      {onChallenge && <button className="btn ghost small" onClick={() => onChallenge(a.id)}>Challenge {a.id}</button>}
                    </div>
                    <div className="seg" role="group" aria-label={`Your judgment of ${a.id}`}>
                      {([[null, 'Go by the evidence'], ['validated', 'I know it is true'], ['invalidated', 'I know it is false'], ['unsure', 'Unsure']] as const).map(([s, label]) => (
                        <button key={label} type="button" aria-pressed={o.status === s} disabled={!setOverrides}
                          onClick={() => setOverrides?.((cur) => ({ ...cur, [a.id]: { ...o, status: s } }))}>{label}</button>
                      ))}
                    </div>
                    {(o.status === 'validated' || o.status === 'invalidated') && (
                      <input className="input" placeholder="How do you know? e.g. '12 of 15 clinics I called said yes'" value={o.note}
                        disabled={!setOverrides} maxLength={600}
                        onChange={(ev) => setOverrides?.((cur) => ({ ...cur, [a.id]: { ...o, note: ev.target.value } }))} />
                    )}
                  </div>
                )}
              </article>
            )
          })}
        </div>
      )}

      {tab === 'reviewers' && (
        <div className="reviewers">
          {run.reviews.map((r) => (
            <article className="card pad reviewer" key={r.role}>
              <h3>{r.role}<b>{r.score}<span className="small muted">/10</span></b></h3>
              <p style={{ marginTop: '0.5rem' }}>{r.summary}</p>
              <ul>
                {r.claims.map((c, i) => (
                  <li key={i}>
                    {c.text}{' '}
                    {c.supported ? (
                      c.evidence_ids.map((id) => <button key={id} className="chip" style={{ cursor: 'pointer' }} onClick={() => jump(id)}>{id}</button>)
                    ) : (
                      <span className="chip warn" title="This claim cites no evidence">opinion</span>
                    )}
                  </li>
                ))}
              </ul>
              <p className="small" style={{ marginTop: '0.7rem' }}><b>Biggest risk:</b> {r.biggest_risk}</p>
              <div className="q stack" style={{ ['--gap' as string]: '0.45rem' }}>
                <p className="small"><b>Asks you:</b> {r.question_for_founder}</p>
                {setAnswers ? (
                  <textarea className="textarea" rows={2} style={{ minHeight: '3.2rem' }} placeholder="Your answer. Only you can answer this."
                    value={answers[r.role] ?? ''} maxLength={1000} onChange={(e) => setAnswers((cur) => ({ ...cur, [r.role]: e.target.value }))} />
                ) : (
                  answers[r.role] && <p className="small"><span className="hl">You:</span> {answers[r.role]}</p>
                )}
                {onChallenge && <button className="btn ghost small" style={{ justifySelf: 'start' }} onClick={() => onChallenge(r.role)}>Challenge the {r.role}</button>}
              </div>
            </article>
          ))}
        </div>
      )}

      {tab === 'customers' && (
        <div className="stack">
          <p className="notice info small">
            These customers are simulated by an AI model. Use them to anticipate objections and to plan which real people to talk to. They are
            not evidence of demand, so they count for only 20% of the score.
          </p>
          <div className="table-wrap card">
            <table className="personas">
              <thead>
                <tr><th>Who</th><th>Uses today</th><th>Round 1 → 2</th><th>Would pay</th><th>Main objection</th><th>In their words</th></tr>
              </thead>
              <tbody>
                {run.personas.map((p) => (
                  <tr key={p.name}>
                    <td><b>{p.name}</b><br /><span className="small muted">{p.segment}</span></td>
                    <td className="small">{p.current_solution}</td>
                    <td>
                      <span className={`intent ${p.round1.intent}`}>{p.round1.intent}</span>
                      {p.round2 && (
                        <>{' → '}<span className={`intent ${p.round2.intent}`}>{p.round2.intent}</span>
                          {p.round2.changed && <span className="small muted" style={{ display: 'block', marginTop: '0.3rem' }}>{p.round2.why_changed}</span>}</>
                      )}
                    </td>
                    <td className="small">{p.round1.max_price}</td>
                    <td className="small">{p.round1.objection}</td>
                    <td className="small"><i>“{(p.round2 ?? p.round1).reaction}”</i></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === 'competitors' && (
        <div className="stack" style={{ ['--gap' as string]: '0.6rem' }}>
          {run.competitors.length === 0 && <p className="muted">No competitors were found in search results. Search for them yourself: "nobody does this" is rarely true.</p>}
          {run.competitors.map((c) => (
            <div className="card pad" key={c.name}>
              <h3>{c.url ? <a href={c.url} target="_blank" rel="noreferrer">{c.name}</a> : c.name}</h3>
              <p className="small" style={{ marginTop: '0.3rem' }}>{c.what_they_do}</p>
              <p className="small muted" style={{ marginTop: '0.3rem' }}><b>Difference:</b> {c.how_idea_differs}</p>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

function highlight(text: string, quote: string) {
  const q = quote.trim()
  const idx = q.length > 12 ? text.toLowerCase().indexOf(q.toLowerCase().slice(0, Math.min(q.length, 80))) : -1
  if (idx === -1) return text
  const end = idx + Math.min(q.length, text.length - idx)
  return (
    <>
      {text.slice(0, idx)}
      <mark>{text.slice(idx, end)}</mark>
      {text.slice(end)}
    </>
  )
}

function ChallengeBox({
  view, readOnly, onUpdate, target, setTarget, voice, onApply,
}: {
  view: RunView
  readOnly: boolean
  onUpdate: Update
  target: string
  setTarget: (t: string) => void
  voice: boolean
  onApply?: (aid: string, status: string) => void
}) {
  const { run } = view
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function send() {
    setError('')
    setBusy(true)
    try {
      onUpdate(await api.challenge(run.id, target, text))
      setText('')
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  if (readOnly && run.challenges.length === 0) return null
  return (
    <section className="card challenge-box">
      <h3>Push back on the agent</h3>
      <p className="small muted" style={{ marginTop: '0.3rem' }}>
        Disagree with a source, an assumption or a reviewer? Say why. The agent must either concede or defend its view with evidence. It is
        told never to just agree with you.
      </p>
      {!readOnly && (
        <div className="stack" style={{ ['--gap' as string]: '0.6rem', marginTop: '0.9rem' }}>
          <select className="select" value={target} onChange={(e) => setTarget(e.target.value)} aria-label="What you are challenging">
            <option value="general">The analysis in general</option>
            {run.verdict && <option value="verdict">The verdict ({run.verdict.label})</option>}
            {run.assumptions.map((a) => <option key={a.id} value={a.id}>{a.id}: {a.statement.slice(0, 70)}</option>)}
            {run.reviews.map((r) => <option key={r.role} value={r.role}>The {r.role}'s review</option>)}
            {run.evidence.map((e) => <option key={e.id} value={e.id}>Evidence {e.id} ({e.assumption_id}, {e.stance})</option>)}
          </select>
          <div className="row" style={{ alignItems: 'flex-start', flexWrap: 'nowrap' }}>
            <textarea className="textarea" rows={2} value={text} onChange={(e) => setText(e.target.value)} maxLength={1500}
              placeholder="e.g. That price survey is about the US; clinics here already pay for SMS reminders." />
            {voice && <Mic onText={(t) => setText((v) => (v ? v + ' ' : '') + t)} label="Say your challenge" />}
          </div>
          <div><button className="btn line" onClick={send} disabled={busy || text.trim().length < 5}>{busy ? 'The agent is thinking…' : 'Send challenge'}</button></div>
          {error && <p className="notice" role="alert">{error}</p>}
        </div>
      )}
      <div className="thread">
        {[...run.challenges].reverse().map((c) => (
          <div key={c.id} className="stack" style={{ ['--gap' as string]: '0.45rem' }}>
            <div className="founder small"><b>You, on {c.target}:</b> {c.text}</div>
            <div className="agent small">
              <b>{c.outcome === 'agent_concedes' ? 'Agent concedes' : c.outcome === 'agent_holds' ? 'Agent holds its view' : 'Agent partly agrees'}:</b>{' '}
              {c.response}
              {c.evidence_ids.length > 0 && <span className="mono"> [{c.evidence_ids.join(', ')}]</span>}
              {onApply && c.suggested_status && /^A\d+$/.test(c.target) && (
                <div style={{ marginTop: '0.4rem' }}>
                  <button className="btn line small" onClick={() => onApply(c.target, c.suggested_status!)}>
                    Mark {c.target} as {c.suggested_status}
                  </button>
                  <span className="small muted"> Only if you agree.</span>
                </div>
              )}
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}

// ─────────────────────── checkpoint 3 ───────────────────────

const CHOICES = [
  { key: 'go', label: 'Go', help: 'Build the smallest version', agent: 'GO' },
  { key: 'test', label: 'Test first', help: 'Run the 48-hour test', agent: 'TEST FIRST' },
  { key: 'pivot', label: 'Pivot', help: 'Change the core assumption', agent: 'PIVOT' },
  { key: 'stop', label: 'Stop', help: 'Drop it, keep the learning', agent: 'RETHINK' },
] as const

function VerdictPanel({ run }: { run: Run }) {
  const v = run.verdict
  if (!v) return null
  const p = run.prediction
  const summary = `The agent's verdict is ${v.label}, ${v.overall} out of 100. ${v.reasons.join(' ')}`
  return (
    <section className="card verdict">
      <div>
        <div className="spread">
          <span className="small muted">Agent's recommendation · computed in code</span>
          <button className="btn ghost small" onClick={() => speak(summary)}>Read aloud</button>
        </div>
        <div className={`verdict-label ${v.label.replace(' ', '-')} ${v.label}`} style={{ marginTop: '0.4rem' }}>{v.label}</div>
        <p className="muted" style={{ marginTop: '0.3rem' }}>{VERDICT_HELP[v.label]} · {v.overall}/100</p>
        <ul>{v.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
        {p && (
          <div className="vs">
            <div><span className="small muted">You predicted</span><b className="hl">{p.expected_verdict}</b><span className="small mono">{p.confidence}% sure</span></div>
            <span className="mono muted">vs</span>
            <div><span className="small muted">The evidence says</span><b>{v.label}</b><span className="small mono">{v.overall}/100</span></div>
          </div>
        )}
      </div>
      <div>
        <div className="meter-row"><span>Evidence (55%)</span><span className="meter"><i style={{ width: `${v.evidence_score}%` }} /></span><b>{v.evidence_score}</b></div>
        <div className="meter-row"><span>Reviewers (25%)</span><span className="meter"><i style={{ width: `${v.reviewer_score}%` }} /></span><b>{v.reviewer_score}</b></div>
        <div className="meter-row"><span>Simulated customers (20%)</span><span className="meter"><i style={{ width: `${v.persona_score}%` }} /></span><b>{v.persona_score}</b></div>
        <div style={{ marginTop: '1.2rem' }}>
          {v.assumption_scores.map((s) => {
            const a = run.assumptions.find((x) => x.id === s.id)
            return (
              <div className="meter-row" key={s.id} title={a?.statement}>
                <span className="small"><span className="mono">{s.id}</span> {a?.risk}{s.basis === 'founder_override' ? ' · you' : s.basis === 'no_evidence' ? ' · no evidence' : ''}</span>
                <span className="meter"><i style={{ width: `${s.confidence}%`, background: s.support < -0.05 ? 'var(--contra)' : s.support > 0.05 ? 'var(--support)' : 'var(--neutral)' }} /></span>
                <b>{s.confidence}</b>
              </div>
            )
          })}
        </div>
        <details className="small" style={{ marginTop: '1rem' }}>
          <summary>How this is calculated</summary>
          <p style={{ marginTop: '0.4rem' }}>{v.formula}</p>
        </details>
      </div>
    </section>
  )
}

function TestPlanCard({ run, pass, kill, setPass, setKill }: { run: Run; pass: string; kill: string; setPass?: (s: string) => void; setKill?: (s: string) => void }) {
  const t = run.test_plan
  if (!t) return null
  const a = run.assumptions.find((x) => x.id === t.assumption_id)
  return (
    <section className="card pad test-plan stack" style={{ ['--gap' as string]: '0.6rem' }}>
      <span className="small muted">Cheapest real-world test · {t.duration_hours} hours · {t.cost_estimate}</span>
      <h3>{t.method}</h3>
      <p className="small"><b>Tests {t.assumption_id}:</b> {a?.statement}</p>
      <p>{t.hypothesis}</p>
      <ol>{t.steps.map((s, i) => <li key={i}>{s}</li>)}</ol>
      <p className="small"><b>Measure:</b> {t.metric}</p>
      <div className="row" style={{ alignItems: 'stretch' }}>
        <label className="field" style={{ flex: '1 1 14rem' }}>
          <span>Pass if</span>
          <input className="input" value={pass} disabled={!setPass} onChange={(e) => setPass?.(e.target.value)} maxLength={300} />
        </label>
        <label className="field" style={{ flex: '1 1 14rem' }}>
          <span>Kill it if</span>
          <input className="input" value={kill} disabled={!setKill} onChange={(e) => setKill?.(e.target.value)} maxLength={300} />
        </label>
      </div>
      {setPass && <p className="small muted">Set these numbers now, before you run the test, so the result can't be argued away later.</p>}
    </section>
  )
}

export function DecisionStep({ view, readOnly, onUpdate, voice }: { view: RunView; readOnly: boolean; onUpdate: Update; voice: boolean }) {
  const { run } = view
  const [choice, setChoice] = useState<string>('')
  const [reason, setReason] = useState('')
  const [pass, setPass] = useState(run.test_plan?.pass_threshold ?? '')
  const [kill, setKill] = useState(run.test_plan?.kill_threshold ?? '')
  const [target, setTarget] = useState('verdict')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit() {
    setError('')
    if (!choice) return setError('Pick one of the four options.')
    if (reason.trim().length < 15) return setError("Write at least a sentence on why. That's the part only you can do.")
    setBusy(true)
    try {
      onUpdate(await api.decide(run.id, { choice, reason, pass_threshold: pass, kill_threshold: kill }))
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  return (
    <section className="stack" style={{ ['--gap' as string]: '1.25rem' }}>
      <VerdictPanel run={run} />
      <TestPlanCard run={run} pass={pass} kill={kill} setPass={readOnly ? undefined : setPass} setKill={readOnly ? undefined : setKill} />
      {!readOnly && (
        <div className="yourcall pad stack">
          <span className="yourcall-label">Your call · 3 of 3</span>
          <h3>The agent recommends. You decide.</h3>
          <div className="choices" role="group" aria-label="Your decision">
            {CHOICES.map((c) => (
              <button key={c.key} type="button" className="choice" aria-pressed={choice === c.key} onClick={() => setChoice(c.key)}>
                <b>{c.label}</b><span>{c.help}</span>
                {run.verdict?.label === c.agent && <span className="agent-pick">agent's pick</span>}
              </button>
            ))}
          </div>
          <label className="field">
            <span>Why? What do you know, or believe, that tips it?</span>
            <div className="row" style={{ alignItems: 'flex-start', flexWrap: 'nowrap' }}>
              <textarea className="textarea" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000}
                placeholder="e.g. The price risk is real, but I have 3 clinics ready to pilot. I'll run the pre-sale test this week." />
              {voice && <Mic onText={(t) => setReason((v) => (v ? v + ' ' : '') + t)} label="Say your reasoning" />}
            </div>
          </label>
          {choice && run.verdict && CHOICES.find((c) => c.key === choice)?.agent !== run.verdict.label && (
            <p className="small" style={{ color: 'var(--mark-ink)' }}>
              You're going against the agent's recommendation. That's allowed. Make sure your reason says what you know that the evidence doesn't.
            </p>
          )}
          {error && <p className="notice" role="alert">{error}</p>}
          <div><button className="btn mark big" onClick={submit} disabled={busy}>{busy ? 'Saving…' : 'Record my decision'}</button></div>
        </div>
      )}
      <ChallengeBox view={view} readOnly={readOnly} onUpdate={onUpdate} target={target} setTarget={setTarget} voice={voice} />
      <details>
        <summary>Review the evidence again</summary>
        <div style={{ marginTop: '1rem' }}><ReadOnlyBoard run={run} /></div>
      </details>
    </section>
  )
}

function ReadOnlyBoard({ run }: { run: Run }) {
  const trust = Object.fromEntries(run.evidence.filter((e) => e.founder_trust).map((e) => [e.id, e.founder_trust as string]))
  const overrides = Object.fromEntries(run.assumptions.map((a) => [a.id, { status: a.founder_status, note: a.founder_note }]))
  const answers = Object.fromEntries(run.reviews.map((r) => [r.role, r.founder_answer]))
  return <Board run={run} trust={trust} overrides={overrides} answers={answers} />
}

// ───────────────────────── done ─────────────────────────

export function DoneStep({ view }: { view: RunView }) {
  const { run, time, usage } = view
  const d = run.decision!
  const label = CHOICES.find((c) => c.key === d.choice)?.label ?? d.choice
  const summary = `You decided: ${label}. ${d.reason} The agent recommended ${run.verdict?.label}. This check saved about ${fmtDuration(time.saved_minutes * 60)}.`
  return (
    <section className="stack" style={{ ['--gap' as string]: '1.25rem' }}>
      <div className="yourcall pad stack" style={{ ['--gap' as string]: '0.7rem' }}>
        <span className="yourcall-label">Your decision</span>
        <div className="verdict-label" style={{ fontSize: 'clamp(2.2rem, 5vw, 3.4rem)' }}>{label}</div>
        <p style={{ fontSize: '1.08rem' }}>{d.reason}</p>
        {(d.pass_threshold || d.kill_threshold) && (
          <p className="small"><b>Pass if:</b> {d.pass_threshold || '—'} · <b>Kill if:</b> {d.kill_threshold || '—'}</p>
        )}
        <p className="small muted">
          Agent recommended {run.verdict?.label} ({run.verdict?.overall}/100) · {d.agrees_with_agent ? 'you agreed' : 'you decided differently'}
          {run.prediction && <> · you first predicted {run.prediction.expected_verdict} at {run.prediction.confidence}%</>}
        </p>
        <div className="row">
          <a className="btn" href={api.reportUrl(run.id)} download>Download report (Markdown)</a>
          <a className="btn line" href={`#/run/${run.id}/report`} target="_blank" rel="noreferrer">Print or save as PDF</a>
          <button className="btn ghost" onClick={() => speak(summary)}>Read aloud</button>
        </div>
      </div>
      <div className="row" style={{ alignItems: 'stretch' }}>
        <div style={{ flex: '1 1 18rem' }}><TimeMeter t={time} /></div>
        <div className="card timemeter" style={{ flex: '1 1 18rem' }}>
          <span className="small muted">What it used</span>
          <div className="big">{usage.llm_calls} calls</div>
          <p className="small muted" style={{ marginTop: '0.6rem' }}>
            {usage.total_tokens.toLocaleString()} tokens · {usage.searches} searches · {usage.pages_fetched} pages read
            {usage.fallbacks > 0 && ` · ${usage.fallbacks} backup-model switch(es)`} · cost 0
          </p>
          <p className="small mono muted" style={{ marginTop: '0.4rem' }}>{Object.keys(usage.by_model).join(', ')}</p>
        </div>
      </div>
      <VerdictPanel run={run} />
      <TestPlanCard run={run} pass={d.pass_threshold} kill={d.kill_threshold} />
      <ReadOnlyBoard run={run} />
      {run.challenges.length > 0 && <ChallengeBox view={view} readOnly onUpdate={() => {}} target="general" setTarget={() => {}} voice={false} />}
    </section>
  )
}
