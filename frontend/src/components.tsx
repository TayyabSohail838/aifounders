import { useEffect, useRef, useState } from 'react'
import { api } from './api'
import type { Evidence, TimeReport } from './types'

export function Logo() {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="7" fill="#14202E" />
      <line x1="5" y1="16" x2="27" y2="16" stroke="#8FA0B3" strokeWidth="2" />
      <line x1="16" y1="9" x2="16" y2="23" stroke="#8FA0B3" strokeWidth="1.5" />
      <circle cx="10" cy="16" r="3" fill="#E8590C" />
      <circle cx="21" cy="16" r="3.4" fill="#4C8DFF" />
      <circle cx="25" cy="16" r="2.4" fill="#4C8DFF" />
    </svg>
  )
}

/** Records speech and turns it into text with free Whisper on Groq. */
export function Mic({ onText, label = 'Speak instead of typing' }: { onText: (t: string) => void; label?: string }) {
  const [state, setState] = useState<'idle' | 'rec' | 'busy'>('idle')
  const [error, setError] = useState('')
  const rec = useRef<MediaRecorder | null>(null)
  const chunks = useRef<Blob[]>([])

  async function start() {
    setError('')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const mr = new MediaRecorder(stream)
      chunks.current = []
      mr.ondataavailable = (e) => e.data.size && chunks.current.push(e.data)
      mr.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop())
        setState('busy')
        try {
          const text = await api.transcribe(new Blob(chunks.current, { type: mr.mimeType || 'audio/webm' }))
          if (text) onText(text)
        } catch (e) {
          setError((e as Error).message)
        } finally {
          setState('idle')
        }
      }
      mr.start()
      rec.current = mr
      setState('rec')
      window.setTimeout(() => mr.state === 'recording' && mr.stop(), 120_000)
    } catch {
      setError('Microphone blocked. Allow it in the browser bar, or type instead.')
    }
  }

  return (
    <span className="row" style={{ gap: '0.4rem' }}>
      {error && <span className="small" style={{ color: 'var(--contra)' }}>{error}</span>}
      <button
        type="button"
        className={`mic ${state === 'rec' ? 'on' : ''}`}
        onClick={() => (state === 'rec' ? rec.current?.stop() : state === 'idle' && start())}
        aria-label={state === 'rec' ? 'Stop recording' : label}
        title={state === 'rec' ? 'Stop recording' : label}
        disabled={state === 'busy'}
      >
        {state === 'busy' ? (
          <span className="mono">…</span>
        ) : state === 'rec' ? (
          <svg viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="6" width="12" height="12" rx="2" /></svg>
        ) : (
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
            <rect x="9" y="3" width="6" height="11" rx="3" />
            <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
          </svg>
        )}
      </button>
    </span>
  )
}

/**
 * The proof line: one axis per assumption, from "contradicted" to "supported".
 * Each tick is a piece of evidence, placed by stance and strength. Doubted
 * evidence is hollow; unverified quotes are dashed. The marker is the score.
 */
export function ProofLine({
  evidence,
  support,
  activeId,
  onPick,
}: {
  evidence: Evidence[]
  support: number | null
  activeId?: string | null
  onPick?: (id: string) => void
}) {
  const W = 600
  const mid = W / 2
  const lanes: Record<string, number> = {}
  const ticks = evidence.map((e) => {
    const sign = e.stance === 'supports' ? 1 : e.stance === 'contradicts' ? -1 : 0
    const base = sign === 0 ? 0 : 0.25 + (e.strength - 1) * 0.3
    const key = `${sign}:${e.strength}`
    const lane = (lanes[key] = (lanes[key] ?? -1) + 1)
    const x = mid + sign * base * (mid - 24) + (lane % 2 ? 1 : -1) * Math.ceil(lane / 2) * 15 * (sign || 1)
    return { e, x: Math.max(12, Math.min(W - 12, x)), r: 4 + e.strength * 1.6 }
  })
  const markerX = support === null ? null : mid + support * (mid - 12)
  const color = (e: Evidence) =>
    e.stance === 'supports' ? 'var(--support)' : e.stance === 'contradicts' ? 'var(--contra)' : 'var(--neutral)'

  return (
    <div className="proof">
      <svg viewBox={`0 0 ${W} 46`} role="img"
        aria-label={`Evidence map: ${evidence.filter((e) => e.stance === 'supports').length} supporting, ${evidence.filter((e) => e.stance === 'contradicts').length} contradicting`}>
        <line x1="0" y1="23" x2={W} y2="23" stroke="var(--rule-strong)" strokeWidth="1.5" />
        <line x1={mid} y1="12" x2={mid} y2="34" stroke="var(--rule-strong)" strokeWidth="1" />
        {markerX !== null && (
          <g>
            <rect x={Math.min(mid, markerX)} y="21" width={Math.abs(markerX - mid)} height="4" fill="var(--ink)" opacity="0.85" rx="2" />
            <path d={`M${markerX} 4 l5 7 h-10 z`} fill="var(--ink)" />
          </g>
        )}
        {ticks.map(({ e, x, r }) => {
          const doubted = e.founder_trust === 'doubted'
          return (
            <circle
              key={e.id}
              className={`proof-tick ${activeId === e.id ? 'active' : ''}`}
              cx={x}
              cy="23"
              r={r}
              fill={doubted ? 'var(--sheet)' : color(e)}
              stroke={color(e)}
              strokeWidth={doubted ? 2 : e.founder_trust === 'trusted' ? 2.5 : 1}
              strokeDasharray={e.quote_verified ? undefined : '2 2'}
              opacity={doubted ? 0.8 : e.quote_verified ? 0.92 : 0.55}
              onClick={() => onPick?.(e.id)}
              tabIndex={onPick ? 0 : undefined}
              onKeyDown={(ev) => ev.key === 'Enter' && onPick?.(e.id)}
            >
              <title>{`${e.id} ${e.stance}, strength ${e.strength}${e.quote_verified ? '' : ', quote not verified'}${doubted ? ', you doubted it' : ''}`}</title>
            </circle>
          )
        })}
      </svg>
      <div className="axis-labels">
        <span>contradicted</span>
        <span>unknown</span>
        <span>supported</span>
      </div>
    </div>
  )
}

export function fmtDuration(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds)} s`
  const m = Math.round(seconds / 60)
  if (m < 60) return `${m} min`
  return `${Math.floor(m / 60)} h ${m % 60} min`
}

export function TimeMeter({ t }: { t: TimeReport }) {
  const base = t.baseline_minutes * 60
  const a = Math.min((t.agent_seconds / base) * 100, 100)
  const h = Math.min((t.human_seconds / base) * 100, 100 - a)
  return (
    <div className="timemeter card">
      <span className="small muted">{t.complete ? 'Time saved on this check' : 'Time spent so far'}</span>
      <div className="big">
        {t.complete ? fmtDuration(t.saved_minutes * 60) : fmtDuration(t.agent_seconds + t.human_seconds)}
      </div>
      {t.complete && <span className="small muted">{t.saved_percent}% less than doing it by hand</span>}
      <div className="timebar" aria-hidden="true">
        <div className="a" style={{ width: `${a}%` }} />
        <div className="h" style={{ width: `${h}%` }} />
      </div>
      <div className="legend">
        <span><i style={{ background: 'var(--ink)' }} />Agent {fmtDuration(t.agent_seconds)}</span>
        <span><i style={{ background: 'var(--mark)' }} />You {fmtDuration(t.human_seconds)}</span>
        <span><i style={{ background: 'var(--paper)', border: '1px solid var(--rule-strong)' }} />By hand ≈ {fmtDuration(base)}</span>
      </div>
      <details className="small" style={{ marginTop: '0.7rem' }}>
        <summary>How the manual time is estimated</summary>
        <ul style={{ paddingLeft: '1rem', margin: '0.4rem 0 0' }}>
          {t.baseline_rows.map((r) => (
            <li key={r.step}>{r.step}: {r.minutes} min</li>
          ))}
        </ul>
      </details>
    </div>
  )
}

export function useToast(): [string, (m: string) => void] {
  const [msg, setMsg] = useState('')
  useEffect(() => {
    if (!msg) return
    const t = window.setTimeout(() => setMsg(''), 5000)
    return () => window.clearTimeout(t)
  }, [msg])
  return [msg, setMsg]
}

export function speak(text: string) {
  if (!('speechSynthesis' in window)) return
  window.speechSynthesis.cancel()
  const u = new SpeechSynthesisUtterance(text)
  u.rate = 1.02
  window.speechSynthesis.speak(u)
}
