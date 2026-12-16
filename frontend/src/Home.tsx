import { useEffect, useState } from 'react'
import { api } from './api'
import { Mic } from './components'
import type { Health, RunSummary } from './types'

const STATUS_LABEL: Record<string, string> = {
  framing: 'Framing',
  awaiting_assumptions: 'Waiting for you: assumptions',
  researching: 'Researching',
  debating: 'Reviewers debating',
  simulating: 'Simulating customers',
  awaiting_review: 'Waiting for you: evidence review',
  finalizing: 'Computing verdict',
  awaiting_decision: 'Waiting for you: decision',
  decided: 'Decided',
  error: 'Stopped: needs a retry',
}

const EXAMPLE =
  'An app that lets small clinics in Lahore take appointments over WhatsApp, with automatic reminders to cut no-shows. Clinics pay a monthly fee.'

export default function Home({ health, openSettings }: { health: Health | null; openSettings: () => void }) {
  const [idea, setIdea] = useState('')
  const [market, setMarket] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [runs, setRuns] = useState<RunSummary[]>([])
  const [stats, setStats] = useState<{ decided_runs: number; total_saved_minutes: number; avg_spent_minutes: number } | null>(null)

  useEffect(() => {
    api.listRuns().then((r) => setRuns(r.runs)).catch(() => {})
    api.stats().then(setStats).catch(() => {})
  }, [])

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setError('')
    if (idea.trim().length < 20) {
      setError('Describe the idea in at least a sentence: who it is for and what it does.')
      return
    }
    setBusy(true)
    try {
      const view = await api.start(idea.trim(), market.trim())
      window.location.hash = `#/run/${view.run.id}`
    } catch (err) {
      setError((err as Error).message)
      setBusy(false)
    }
  }

  const sample = runs.find((r) => r.demo)
  const mine = runs.filter((r) => !r.demo)

  return (
    <div className="home">
      <section className="home-hero">
        <div>
          <h1>
            Check the idea <span className="strike">after</span> <span className="hl">before</span> you build it.
          </h1>
          <p className="lede">
            Proofline turns your idea into the assumptions it depends on, searches the web for evidence for and against
            each one, and has four reviewers argue over it. You judge the evidence and make the call.
          </p>

          <form className="idea-form" onSubmit={submit}>
            <label className="field">
              <span>What are you about to spend months on?</span>
              <div className="idea-box">
                <textarea
                  className="textarea"
                  value={idea}
                  onChange={(e) => setIdea(e.target.value)}
                  placeholder={EXAMPLE}
                  maxLength={3000}
                />
                <span className="mic-slot">
                  <Mic onText={(t) => setIdea((v) => (v ? v + ' ' : '') + t)} label="Describe your idea out loud" />
                </span>
              </div>
            </label>
            <div className="form-foot">
              <label className="field">
                <span>Market or country <span className="muted">(optional)</span></span>
                <input className="input" value={market} onChange={(e) => setMarket(e.target.value)} placeholder="e.g. Pakistan, small clinics" maxLength={200} />
              </label>
              <button className="btn big" type="submit" disabled={busy || (health !== null && !health.ready)}>
                {busy ? 'Starting…' : 'Start the check'}
              </button>
            </div>
            {!idea && (
              <button type="button" className="btn ghost small" style={{ marginTop: '0.5rem' }} onClick={() => { setIdea(EXAMPLE); setMarket('Pakistan') }}>
                Use the example idea
              </button>
            )}
            {health && !health.ready && (
              <p className="notice" style={{ marginTop: '1rem' }}>
                This server has no AI key yet. <button className="btn line small" type="button" onClick={openSettings}>Add a free key</button>
              </p>
            )}
            {error && <p className="notice" role="alert" style={{ marginTop: '1rem' }}>{error}</p>}
          </form>
        </div>

        <aside className="card who-decides" aria-label="Who decides what">
          <h3>Who does what</h3>
          <div className="who-row small muted"><b>Agent</b><b className="hl" style={{ justifySelf: 'start' }}>You</b></div>
          <div className="who-row">
            <span className="agent">Lists the 5 riskiest assumptions</span>
            <span>Edit them, and predict the outcome before seeing any evidence</span>
          </div>
          <div className="who-row">
            <span className="agent">Finds evidence on the web and checks every quote against its page</span>
            <span>Trust or doubt each piece; overrule it with what you know</span>
          </div>
          <div className="who-row">
            <span className="agent">Four reviewers argue, citing evidence or marked as opinion</span>
            <span>Answer their hardest questions; challenge any claim</span>
          </div>
          <div className="who-row">
            <span className="agent">Computes a verdict with a visible formula and drafts a 48-hour test</span>
            <span>Make the call and set the kill criteria</span>
          </div>
          <p className="small muted" style={{ marginTop: '1rem' }}>
            About 10 minutes of your time, against roughly 6 hours of desk research by hand. Free models only.
          </p>
          {sample && (
            <a className="btn line" style={{ marginTop: '1rem', width: '100%' }} href={`#/run/${sample.id}`}>
              See a finished sample check
            </a>
          )}
        </aside>
      </section>

      {(mine.length > 0 || (stats && stats.decided_runs > 0)) && (
        <section className="runs-list">
          <div className="spread">
            <h2>Your checks</h2>
            {stats && stats.decided_runs > 0 && (
              <div className="stats-strip">
                <span><b>{stats.decided_runs}</b>decided</span>
                <span><b>{Math.round(stats.total_saved_minutes / 60)} h</b>saved in total</span>
                <span><b>{stats.avg_spent_minutes} min</b>average per check</span>
              </div>
            )}
          </div>
          <ul>
            {mine.map((r) => (
              <li key={r.id}>
                <a className="run-item card" href={`#/run/${r.id}`}>
                  <span>
                    <b>{r.title}</b>
                    <span className="small muted" style={{ display: 'block' }}>
                      {new Date(r.created_at * 1000).toLocaleDateString()} · {STATUS_LABEL[r.status] ?? r.status}
                    </span>
                  </span>
                  <span className="row">
                    {r.verdict && <span className="chip">agent: {r.verdict}</span>}
                    {r.decision && <span className="chip human">you: {r.decision.toUpperCase()}</span>}
                  </span>
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
