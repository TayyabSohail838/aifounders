export type Status =
  | 'framing'
  | 'awaiting_assumptions'
  | 'researching'
  | 'debating'
  | 'simulating'
  | 'awaiting_review'
  | 'finalizing'
  | 'awaiting_decision'
  | 'decided'
  | 'error'

export type VerdictLabel = 'GO' | 'TEST FIRST' | 'PIVOT' | 'RETHINK'
export type Stance = 'supports' | 'contradicts' | 'neutral'
export type Intent = 'yes' | 'maybe' | 'no'

export interface Assumption {
  id: string
  statement: string
  category: 'desirability' | 'viability' | 'feasibility' | 'market'
  risk: 'critical' | 'high' | 'medium'
  rationale: string
  origin: 'agent' | 'edited' | 'founder'
  queries: string[]
  founder_status: 'validated' | 'invalidated' | 'unsure' | null
  founder_note: string
}

export interface Source {
  id: string
  url: string
  title: string
  domain: string
  snippet: string
  fetched: boolean
  excerpt: string
}

export interface Evidence {
  id: string
  assumption_id: string
  source_id: string
  quote: string
  stance: Stance
  strength: number
  reasoning: string
  quote_verified: boolean
  founder_trust: 'trusted' | 'doubted' | null
}

export interface Review {
  role: string
  score: number
  summary: string
  claims: { text: string; evidence_ids: string[]; supported: boolean }[]
  biggest_risk: string
  question_for_founder: string
  founder_answer: string
}

export interface PersonaRound {
  reaction: string
  intent: Intent
  max_price: string
  objection: string
  changed: boolean
  why_changed: string
}

export interface Persona {
  name: string
  segment: string
  profile: string
  current_solution: string
  round1: PersonaRound
  round2: PersonaRound | null
}

export interface Challenge {
  id: string
  target: string
  text: string
  response: string
  outcome: 'agent_concedes' | 'agent_holds' | 'partly'
  evidence_ids: string[]
  suggested_status: 'validated' | 'invalidated' | 'unsure' | null
}

export interface AssumptionScore {
  id: string
  support: number
  coverage: number
  confidence: number
  basis: 'evidence' | 'founder_override' | 'no_evidence'
}

export interface Verdict {
  label: VerdictLabel
  overall: number
  evidence_score: number
  reviewer_score: number
  persona_score: number
  assumption_scores: AssumptionScore[]
  reasons: string[]
  riskiest_assumption_id: string | null
  formula: string
}

export interface TestPlan {
  assumption_id: string
  hypothesis: string
  method: string
  steps: string[]
  metric: string
  pass_threshold: string
  kill_threshold: string
  cost_estimate: string
  duration_hours: number
}

export interface Run {
  id: string
  workspace: string
  created_at: number
  status: Status
  error: string | null
  failed_stage: string | null
  demo: boolean
  idea: {
    raw: string
    market: string
    title: string
    problem: string
    customer: string
    solution: string
    business_model: string
  }
  prediction: { confidence: number; expected_verdict: VerdictLabel; note: string } | null
  assumptions: Assumption[]
  sources: Source[]
  evidence: Evidence[]
  competitors: { name: string; url: string | null; what_they_do: string; how_idea_differs: string }[]
  reviews: Review[]
  personas: Persona[]
  challenges: Challenge[]
  verdict: Verdict | null
  test_plan: TestPlan | null
  decision: {
    choice: 'go' | 'test' | 'pivot' | 'stop'
    reason: string
    pass_threshold: string
    kill_threshold: string
    agrees_with_agent: boolean
  } | null
  events: { ts: number; stage: string; message: string; level: 'info' | 'warn' | 'error' }[]
}

export interface TimeReport {
  baseline_minutes: number
  baseline_rows: { step: string; minutes: number }[]
  agent_seconds: number
  human_seconds: number
  spent_minutes: number
  saved_minutes: number
  saved_percent: number
  complete: boolean
}

export interface UsageReport {
  llm_calls: number
  total_tokens: number
  prompt_tokens: number
  completion_tokens: number
  by_model: Record<string, { calls: number; prompt_tokens: number; completion_tokens: number }>
  searches: number
  pages_fetched: number
  fallbacks: number
}

export interface RunView {
  run: Run
  time: TimeReport
  usage: UsageReport
  busy: boolean
}

export interface RunSummary {
  id: string
  title: string
  status: Status
  created_at: number
  verdict: VerdictLabel | null
  decision: string | null
  demo: boolean
}

export interface Health {
  ready: boolean
  llm_mode: string
  providers: { groq: boolean; gemini: boolean }
  search: string
  voice: boolean
  using_own_key: boolean
}
