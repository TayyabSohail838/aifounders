import type { Challenge, Health, RunSummary, RunView } from './types'

const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, '') ?? ''

export function workspaceId(): string {
  let id = localStorage.getItem('proofline.workspace')
  if (!id) {
    id = crypto.randomUUID().replace(/-/g, '')
    localStorage.setItem('proofline.workspace', id)
  }
  return id
}

export interface Keys {
  groq: string
  gemini: string
  tavily: string
}

export function loadKeys(): Keys {
  return {
    groq: localStorage.getItem('proofline.key.groq') ?? '',
    gemini: localStorage.getItem('proofline.key.gemini') ?? '',
    tavily: localStorage.getItem('proofline.key.tavily') ?? '',
  }
}

export function saveKeys(keys: Keys) {
  for (const [name, value] of Object.entries(keys)) {
    if (value.trim()) localStorage.setItem(`proofline.key.${name}`, value.trim())
    else localStorage.removeItem(`proofline.key.${name}`)
  }
}

function headers(json = true): HeadersInit {
  const keys = loadKeys()
  const h: Record<string, string> = { 'X-Workspace': workspaceId() }
  if (json) h['Content-Type'] = 'application/json'
  if (keys.groq) h['X-Groq-Key'] = keys.groq
  if (keys.gemini) h['X-Gemini-Key'] = keys.gemini
  if (keys.tavily) h['X-Tavily-Key'] = keys.tavily
  return h
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${BASE}${path}`, {
      method,
      headers: headers(),
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, "Can't reach the Proofline server. Check your connection and try again.")
  }
  if (!res.ok) {
    let message = `Request failed (${res.status})`
    try {
      const data = await res.json()
      if (typeof data.detail === 'string') message = data.detail
      else if (Array.isArray(data.detail)) message = data.detail.map((d: { msg: string }) => d.msg).join('; ')
    } catch {
      /* keep the generic message */
    }
    throw new ApiError(res.status, message)
  }
  return res.json() as Promise<T>
}

export const api = {
  health: () => call<Health>('GET', '/api/health'),
  listRuns: () => call<{ runs: RunSummary[] }>('GET', '/api/runs'),
  getRun: (id: string) => call<RunView>('GET', `/api/runs/${id}`),
  start: (idea: string, market: string) => call<RunView>('POST', '/api/runs', { idea, market }),
  approve: (id: string, body: unknown) => call<RunView>('POST', `/api/runs/${id}/assumptions`, body),
  challenge: (id: string, target: string, text: string) =>
    call<RunView & { challenge: Challenge }>('POST', `/api/runs/${id}/challenge`, { target, text }),
  review: (id: string, body: unknown) => call<RunView>('POST', `/api/runs/${id}/review`, body),
  decide: (id: string, body: unknown) => call<RunView>('POST', `/api/runs/${id}/decision`, body),
  retry: (id: string) => call<RunView>('POST', `/api/runs/${id}/retry`),
  advance: (id: string) => call<RunView>('POST', `/api/runs/${id}/advance`),
  remove: (id: string) => call<{ ok: boolean }>('DELETE', `/api/runs/${id}`),
  stats: () =>
    call<{ decided_runs: number; total_saved_minutes: number; avg_saved_minutes: number; avg_spent_minutes: number }>(
      'GET',
      '/api/stats',
    ),
  reportUrl: (id: string) => `${BASE}/api/runs/${id}/report.md`,
  async reportText(id: string): Promise<string> {
    const res = await fetch(`${BASE}/api/runs/${id}/report.md`)
    if (!res.ok) throw new ApiError(res.status, 'Could not load the report.')
    return res.text()
  },
  async transcribe(blob: Blob): Promise<string> {
    const form = new FormData()
    form.append('audio', blob, 'voice.webm')
    const res = await fetch(`${BASE}/api/transcribe`, { method: 'POST', headers: headers(false), body: form })
    if (!res.ok) {
      const data = await res.json().catch(() => ({}))
      throw new ApiError(res.status, data.detail ?? 'Voice input failed.')
    }
    return ((await res.json()) as { text: string }).text
  },
}
