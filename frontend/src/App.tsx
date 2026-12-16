import { useEffect, useState } from 'react'
import { api, loadKeys, saveKeys } from './api'
import { Logo } from './components'
import Home from './Home'
import PrintReport from './PrintReport'
import RunPage from './RunPage'
import type { Health } from './types'

function useHashRoute(): string {
  const [hash, setHash] = useState(window.location.hash || '#/')
  useEffect(() => {
    const on = () => {
      setHash(window.location.hash || '#/')
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  return hash
}

export default function App() {
  const route = useHashRoute()
  const [health, setHealth] = useState<Health | null>(null)
  const [settingsOpen, setSettingsOpen] = useState(false)

  const refreshHealth = () => api.health().then(setHealth).catch(() => setHealth(null))
  useEffect(() => {
    refreshHealth()
  }, [])

  const printMatch = route.match(/^#\/run\/([\w-]+)\/report$/)
  const runMatch = route.match(/^#\/run\/([\w-]+)$/)

  if (printMatch) return <PrintReport id={printMatch[1]} />

  return (
    <>
      <a className="sr-only" href="#main">Skip to content</a>
      <header className="topbar">
        <a className="wordmark" href="#/">
          <Logo />
          Proofline
        </a>
        <nav>
          <a className="btn ghost small" href="#/">New check</a>
          <button className="btn ghost small" onClick={() => setSettingsOpen(true)}>
            Settings{health && !health.ready ? ' ·  needs a key' : ''}
          </button>
        </nav>
      </header>
      <main id="main">
        {runMatch ? (
          <RunPage id={runMatch[1]} health={health} />
        ) : (
          <Home health={health} openSettings={() => setSettingsOpen(true)} />
        )}
      </main>
      {settingsOpen && (
        <Settings
          health={health}
          onClose={() => {
            setSettingsOpen(false)
            refreshHealth()
          }}
        />
      )}
    </>
  )
}

function Settings({ health, onClose }: { health: Health | null; onClose: () => void }) {
  const [keys, setKeys] = useState(loadKeys())
  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [onClose])

  return (
    <>
      <div className="drawer-back" onClick={onClose} />
      <aside className="drawer stack" role="dialog" aria-modal="true" aria-labelledby="settings-title">
        <div className="spread">
          <h2 id="settings-title">Settings</h2>
          <button className="btn ghost small" onClick={onClose}>Close</button>
        </div>
        <p className="muted">
          Proofline runs only on free models. This server{' '}
          {health?.ready ? 'has a shared free key, so you can start right away.' : 'has no shared key yet: add your own free key below.'}{' '}
          If the shared quota is busy, add your own free key. It stays in this browser and is sent only with your requests; it is never saved on the server.
        </p>
        <label className="field">
          <span>Groq API key (free, used for analysis and voice)</span>
          <input className="input mono" value={keys.groq} placeholder="gsk_…" autoComplete="off"
            onChange={(e) => setKeys({ ...keys, groq: e.target.value })} />
          <a className="small" href="https://console.groq.com/keys" target="_blank" rel="noreferrer">Get a free key at console.groq.com</a>
        </label>
        <label className="field">
          <span>Google AI Studio key (free, backup model)</span>
          <input className="input mono" value={keys.gemini} placeholder="AIza…" autoComplete="off"
            onChange={(e) => setKeys({ ...keys, gemini: e.target.value })} />
          <a className="small" href="https://aistudio.google.com/apikey" target="_blank" rel="noreferrer">Get a free key at aistudio.google.com</a>
        </label>
        <label className="field">
          <span>Tavily key (optional, better web search; free 1,000 searches a month)</span>
          <input className="input mono" value={keys.tavily} placeholder="tvly-…" autoComplete="off"
            onChange={(e) => setKeys({ ...keys, tavily: e.target.value })} />
        </label>
        <div className="row">
          <button className="btn" onClick={() => { saveKeys(keys); onClose() }}>Save keys</button>
          <button className="btn line" onClick={() => { const empty = { groq: '', gemini: '', tavily: '' }; setKeys(empty); saveKeys(empty) }}>
            Remove keys
          </button>
        </div>
        {health && (
          <p className="small muted mono">
            mode {health.llm_mode} · groq {health.providers.groq ? 'on' : 'off'} · gemini {health.providers.gemini ? 'on' : 'off'} · search {health.search}
          </p>
        )}
      </aside>
    </>
  )
}
