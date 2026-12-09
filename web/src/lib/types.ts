export type Horizon = 'main' | 'long' | 'short'
export type SessionKind = 'run' | 'long_run' | 'strength' | 'mma' | 'mobility' | 'other'
export type ChecklistKind = 'manual' | 'training' | 'kcal' | 'protein' | 'sleep' | 'alcohol'

export interface Goal {
  id: number
  title: string
  description: string
  horizon: Horizon
  deadline: string | null
  metric_name: string | null
  metric_unit: string | null
  metric_start: number | null
  metric_target: number | null
  metric_current: number | null
  position: number
  archived: boolean
}

export interface PlannedSession {
  id: number
  day: string
  time: string
  kind: SessionKind
  title: string
  description: string
  duration_min: number
  distance_km: number | null
  status: 'planned' | 'done' | 'skipped'
  source: string
}

export interface CheckItem {
  item_id: number
  label: string
  kind: ChecklistKind
  done: boolean | null
  source: 'manual' | 'auto' | 'none'
  weight: number
}

export interface DayCompliance {
  date: string
  done: number
  total: number
  ratio: number
  /** Puntuación ponderada 0-100 (engine/compliance.py). */
  score: number
  is_done_day: boolean
  items: CheckItem[]
}

export interface WeightSeries {
  points: { date: string; kg: number; avg7: number }[]
  current_avg7: number | null
  rate_kg_week: number | null
  start_kg: number
  target_kg: number
}

export type Severity = 'info' | 'warn' | 'alert'

export interface Deviation {
  rule: string
  severity: Severity
  message: string
  count: number
}

export interface Energy {
  tdee_observed: number | null
  tdee_theoretical: number
  correction: number
  confidence: number
  days: number
}

export interface DayPlanSummary {
  sessions: PlannedSession[]
  kcal_target: number | null
  protein_target_g: number | null
  focus: string
}

export interface Dashboard {
  next: DayPlanSummary & { date: string }
  agenda: { today: CalendarEvent[]; upcoming: CalendarEvent[] }
  date: string
  today: string
  phase: { name: string; label: string; week: number | null }
  days_to_race: number | null
  race: { name: string | null; date: string } | null
  program: 'custom' | 'general'
  goals: Record<Horizon, Goal[]>
  plan: DayPlanSummary & {
    fat_min_g: number | null
    carbs_g: number | null
    why: string
    source: string | null
  }
  energy: Energy
  intake: { kcal: number; protein_g: number; meals: number; pending: number }
  checklist: DayCompliance
  week: {
    days: (DayCompliance & { sessions_planned: number; sessions_done: number })[]
    runs_planned: number
    sessions_planned: number
    sessions_done: number
  }
  streak: number
  deviations: Deviation[]
  weight: WeightSeries
  workouts: Workout[]
}

/** De dónde sale una cifra de comida: BD de alimentos, alimento personal o estimación de la IA. */
export type FoodSource = 'db' | 'personal' | 'ai'

export interface MealItem {
  name: string
  kcal: number
  protein_g: number
  quantity?: string
  source?: FoodSource
}

export interface Meal {
  id: number
  day: string
  text: string
  items: MealItem[]
  kcal: number | null
  protein_g: number | null
  confidence: number | null
  status: 'pending' | 'estimated' | 'corrected' | 'failed'
  notes: string
  created_at: string
}

export interface Food {
  id: number
  name: string
  portion: string
  kcal: number
  protein_g: number
  category: string
  source: string
  personal: boolean
}

export interface Workout {
  id: number
  day: string
  text: string
  kind: SessionKind
  duration_min: number | null
  distance_km: number | null
}

export interface ChecklistItem {
  id: number
  label: string
  kind: ChecklistKind
  position: number
  active: boolean
  active_until: string | null
  weight: number | null
}

export interface PlanDay {
  date: string
  phase: string
  kcal_target: number | null
  protein_target_g: number | null
  focus: string
  source: string | null
  sessions: PlannedSession[]
}

export interface WorkBlock {
  from?: string
  until?: string
  start: string
  end: string
  label?: string
}

export interface Profile {
  name: string
  birth_date: string | null
  sex: string
  height_cm: number
  city: string
  occupation: string
  start_weight_kg: number
  target_weight_kg: number
  target_date: string | null
  notes: string
  work_schedule: WorkBlock[]
  vision: string
  ref_race_km: number | null
  ref_race_time_s: number | null
  ref_race_date: string | null
  program: string
  goal_type: GoalType
  days_per_week: number
  activities: Activity[]
  level: 'new' | 'regular'
  train_time: string
  race_name: string
  race_date: string | null
  race_km: number | null
}

export type GoalType = 'fat_loss' | 'muscle' | 'fitness' | 'race'
export type Activity = 'run' | 'strength'

export interface Automations {
  morning_email: boolean
  morning_time: string
  evening_email: boolean
  evening_time: string
}

export type FocusStatus = 'pending' | 'done' | 'partial' | 'missed' | 'cut'

export interface FocusBlock {
  id: number
  focus_id: number
  day: string
  minutes: number
  title: string
  deliverable: string
  area: string
  protected: boolean
  status: FocusStatus
  moved_from: string | null
  note: string
  position: number
}

export interface FocusDay {
  date: string
  cap: number
  used: number
  note: string
  blocks: FocusBlock[]
}

export interface Focus {
  id: number
  title: string
  target_label: string
  target_date: string
  start: string
  end: string
  weekday_cap_min: number
  weekend_cap_min: number
  days: Record<string, { cap: number | null; note: string }>
  areas: string[]
  rules: string
  archived: boolean
  countdown: string
  calendar: FocusDay[]
}

export interface FocusToday {
  focus_id: number
  title: string
  countdown: string
  days_left: number
  active: boolean
  cap: number | null
  note: string
  blocks: FocusBlock[]
}

export interface Me {
  id: number
  username: string
  name: string
  is_admin: boolean
  email: string
  automations: Automations
}

export interface Training {
  program: 'custom' | 'general'
  paces: {
    vdot: number
    easy: string
    marathon: string
    threshold: string
    interval: string
    predicted_marathon: string
    predicted_half: string
  }
  reference: { distance_km: number; time: string; date: string; resumed_on: string | null } | null
  week: {
    monday: string
    phase: string
    number: number | null
    volume_km: number
    long_km: number
    cutback: boolean
    notes: string[]
  } | null
  changes: { day: string; title: string; to_day: string | null; to_time: string | null; reason: string }[]
}

export interface Onboarding {
  needed: boolean
  has_weight: boolean
  has_reference_race: boolean
}

export interface AiStatus {
  enabled: boolean
  available: boolean
  detail: string
  smtp_configured: boolean
  scheduler: { id: string; next_run: string | null }[]
}

export interface AgentRun {
  id: number
  agent: string
  started_at: string
  duration_ms: number
  ok: boolean
  attempts: number
  input_summary: string
  output: unknown
  error: string | null
  cost_usd?: number | null
}

export interface StrategyReview {
  id: number
  week_start: string
  created_at: string
  content: {
    summary?: string
    career?: string[]
    goals_review?: { goal: string; status: string; comment: string }[]
    next_steps?: string[]
    questions?: string[]
    risks?: string[]
    author?: 'ai' | 'template'
  }
}

export interface DailyReviewContent {
  summary?: string
  lines?: string[]
  author?: string
  score?: number
  done?: string[]
  missed?: string[]
  deviations?: string[]
  improvements?: string[]
  tomorrow?: string
  replan_note?: string
}

export type EventKind = 'reminder' | 'exam' | 'deadline' | 'event'

export interface CalendarEvent {
  id: number
  title: string
  kind: EventKind
  day: string
  end_day: string | null
  time: string | null
  notes: string
  done: boolean
  created_at: string
}

export interface CalendarSession {
  id: number | null
  time: string
  kind: SessionKind
  title: string
  description: string
  duration_min: number
  distance_km: number | null
  status: PlannedSession['status']
  preview: boolean
}

export interface CalendarDay {
  date: string
  phase: string
  sessions: CalendarSession[]
  events: CalendarEvent[]
  goals: { id: number; title: string }[]
  key: string | null
}

// ---------------------------------------------------------------- comunidad
export type CommunityGoal = { name: string; date: string; distance_km: number }
export type CommunityProfile = {
  id: number
  alias: string
  city: string
  pace_band: number
  pace_label: string
  slots: string[]
  disciplines: string[]
  goal_name: string | null
  goal_date: string | null
  goal_distance_km: number | null
  visible: boolean
}
export type CommunityOverview = {
  profile: CommunityProfile | null
  defaults: { pace_band: number; pace_label: string; goal: CommunityGoal | null }
  cities: string[]
  slots: { id: string; label: string }[]
  disciplines: string[]
  report_reasons: string[]
  limits: { min_profiles_per_city: number; intros_per_week: number; messages_before_contact: number }
}
export type IntroStatus = 'pending' | 'accepted' | 'declined' | 'closed'
export type CommunityMatch = {
  profile_id: number
  alias: string
  pace_label: string
  goal: CommunityGoal | null
  reasons: string[]
  intro_status: IntroStatus | null
}
export type CommunityMatches = {
  city: string
  visible_in_city: number
  threshold: number
  enough: boolean
  visible: boolean
  matches: CommunityMatch[]
}
export type CommunityIntro = {
  id: number
  other: { profile_id: number; alias: string } | null
  note: string
  status: IntroStatus
  created_at: string
}
export type CommunityIntros = { received: CommunityIntro[]; sent: CommunityIntro[] }
export type CommunityMessage = { id: number; mine: boolean; text: string; created_at: string }
export type CommunityBlock = { profile_id: number; alias: string }
