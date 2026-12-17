import { useCallback, useEffect, useRef, useState } from 'react'
import { api, workspaceId } from './api'
import { TimeMeter } from './components'
import { AssumptionsStep, DecisionStep, DoneStep, ReviewStep, WorkingStep } from './steps'
import type { Health, RunView, Status } from './types'

const STEPS: { label: string; who: string; human?: boolean; statuses: Status[] }[] = [
  { label: 'Frame the idea', who: 'agent', statuses: ['framing'] },
  { label: 'Your assumptions', who: 'you', human: true, statuses: ['awaiting_assumptions'] },
  { label: 'Research', who: 'agent · web', statuses: ['researching'] },
  { label: 'Reviewer debate', who: 'agent · 4 roles', statuses: ['debating'] },
  { label: 'Synthetic customers', who: 'agent · simulated', statuses: ['simulating'] },
  { label: 'Your review', who: 'you', human: true, statuses: ['awaiting_review'] },
  { label: 'Verdict', who: 'code, not a model', statuses: ['finalizing'] },
  { label: 'Your decision', who: 'you', human: true, statuses: ['awaiting_decision'] },
]
const BUSY: Status[] = ['framing', 'researching', 'debating', 'simulating', 'finalizing']

function stepIndex(status: Status, failed: string | null): number {
  if (status === 'decided') return STEPS.length
  const s = status === 'error' ? (failed as Status) : status
  const i = STEPS.findIndex((st) => st.statuses.includes(s))
  return i === -1 ? 0 : i
}

export default function RunPage({ id, health }: { id: string; health: Health | null }) {
  const [view, setView] = useState<RunView | null>(null)
  const [error, setError] = useState('')
  const [retrying, setRetrying] = useState(false)
  const timer = useRef<number | null>(null)

  const load = useCallback(async () => {
    try {
      setView(await api.getRun(id))
      setError('')
    } catch (e) {
      setError((e as Error).message)
    }
  }, [id])

  useEffect(() => {
    setView(null)
    load()
  }, [load])

  const status = view?.run.status
  useEffect(() => {
    if (status && !BUSY.includes(status)) window.scrollTo({ top: 0, behavior: 'smooth' })
  }, [status])
  const working = !!view && (view.busy || BUSY.includes(view.run.status))
  useEffect(() => {
    if (!working) return
    timer.current = window.setInterval(load, 1300)
    return () => {
      if (timer.current) window.clearInterval(timer.current)
    }
  }, [working, load, status])

  // On serverless hosts the server can't work in the background, so the page
  // asks it to run the waiting stage; polling above shows progress meanwhile.
  // Elsewhere this returns at once. At most 3 tries per stage, so a stage the
  // host keeps cutting off can't loop forever.
  const advancing = useRef(false)
  const tries = useRef<Record<string, number>>({})
  const owner = !!view && !view.run.demo && view.run.workspace === workspaceId()
  const waiting = !!view && owner && !view.busy && BUSY.includes(view.run.status)
  useEffect(() => {
    if (!waiting || !status || advancing.current) return
    const key = `${id}:${status}`
    if ((tries.current[key] ?? 0) >= 3) return
    tries.current[key] = (tries.current[key] ?? 0) + 1
    advancing.current = true
    api
      .advance(id)
      .then((v) => setView(v))
      .catch(() => {
        /* polling keeps going; the next poll decides whether to try again */
      })
      .finally(() => {
        advancing.current = false
      })
  }, [waiting, status, id, view])

  if (error && !view) {
    return (
      <div className="home">
        <p className="notice" role="alert">{error}</p>
        <a className="btn line" href="#/" style={{ marginTop: '1rem' }}>Back to start</a>
      </div>
    )
  }
  if (!view) return <div className="home muted">Loading…</div>

  const { run } = view
  const readOnly = run.demo || run.workspace !== workspaceId()
  const current = stepIndex(run.status, run.failed_stage)

  async function retry() {
    setRetrying(true)
    try {
      setView(await api.retry(run.id))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setRetrying(false)
    }
  }

  return (
    <div className="run-layout">
      <ol className="stepper" aria-label="Progress">
        {STEPS.map((s, i) => (
          <li key={s.label} className={`${i < current ? 'done' : i === current ? 'now' : ''} ${s.human ? 'human' : ''}`}
            aria-current={i === current ? 'step' : undefined}>
            <span className="dot">{i < current ? '✓' : i + 1}</span>
            <span>
              {s.label}
              <span className="who">{s.who}</span>
            </span>
          </li>
        ))}
      </ol>

      <div className="run-main">
        <div className="run-head">
          <div className="row" style={{ marginBottom: '0.4rem' }}>
            {run.demo && <span className="chip">sample check · read-only</span>}
            {!run.demo && readOnly && <span className="chip">shared view · read-only</span>}
            {run.idea.market && <span className="chip">{run.idea.market}</span>}
          </div>
          <h2>{run.idea.title || 'New idea'}</h2>
          <p className="raw">{run.idea.raw}</p>
        </div>

        {run.status === 'error' && (
          <div className="notice stack" role="alert" style={{ marginBottom: '1.25rem', ['--gap' as string]: '0.6rem' }}>
            <p><b>The agent stopped.</b> {run.error}</p>
            {!readOnly && (
              <button className="btn" onClick={retry} disabled={retrying}>
                {retrying ? 'Retrying…' : 'Retry from this step'}
              </button>
            )}
          </div>
        )}
        {error && <p className="notice" role="alert" style={{ marginBottom: '1rem' }}>{error}</p>}

        {BUSY.includes(run.status) && <WorkingStep run={run} />}
        {run.status === 'awaiting_assumptions' && <AssumptionsStep view={view} readOnly={readOnly} onUpdate={setView} />}
        {run.status === 'awaiting_review' && (
          <ReviewStep view={view} readOnly={readOnly} onUpdate={setView} voice={!!health?.voice} />
        )}
        {run.status === 'awaiting_decision' && (
          <DecisionStep view={view} readOnly={readOnly} onUpdate={setView} voice={!!health?.voice} />
        )}
        {run.status === 'decided' && <DoneStep view={view} />}
      </div>

      <aside className="notebook card" aria-label="Agent notebook">
        <div style={{ padding: '0.9rem 1rem 0' }}>
          <TimeMeter t={view.time} />
        </div>
        <h3>What the agent did</h3>
        <ol aria-live="polite">
          {[...run.events].reverse().map((e, i) => (
            <li key={i} className={`${e.level} ${e.stage === 'checkpoint' ? 'checkpoint' : ''}`}>
              <time>{new Date(e.ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false })}</time>
              <span>{e.message}</span>
            </li>
          ))}
        </ol>
        <p className="small muted mono" style={{ padding: '0 1rem 1rem' }}>
          {view.usage.llm_calls} model calls · {view.usage.total_tokens.toLocaleString()} tokens · {view.usage.searches} searches ·
          {' '}{view.usage.pages_fetched} pages read · cost 0
        </p>
      </aside>
    </div>
  )
}
