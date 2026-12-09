import type { Activity, GoalType } from '@/lib/types'
import { Field, Input, Select } from '@/components/ui/input'
import { cn } from '@/lib/utils'

/** Preferencias del plan general (engine/general.py). Las usan la bienvenida y Ajustes. */
export interface PlanPrefsValue {
  goal_type: GoalType
  activities: Activity[]
  days_per_week: number
  level: 'new' | 'regular'
  train_time: string
  race_name: string
  race_date: string
  race_km: string
}

export const GOALS: { value: GoalType; label: string }[] = [
  { value: 'fat_loss', label: 'Perder grasa' },
  { value: 'muscle', label: 'Ganar músculo' },
  { value: 'fitness', label: 'Ponerme en forma' },
  { value: 'race', label: 'Preparar una carrera' },
]

const ACTIVITIES: { value: Activity; label: string }[] = [
  { value: 'run', label: 'Correr' },
  { value: 'strength', label: 'Fuerza' },
]

export const RACE_DISTANCES = [
  { km: '5', label: '5 km' },
  { km: '10', label: '10 km' },
  { km: '21.0975', label: 'Media maratón' },
  { km: '42.195', label: 'Maratón' },
]

export function prefsValid(v: PlanPrefsValue): boolean {
  if (v.activities.length === 0 || !/^\d{2}:\d{2}$/.test(v.train_time)) return false
  if (v.goal_type === 'race') return v.race_date !== '' && v.race_km !== ''
  return true
}

export function prefsPayload(v: PlanPrefsValue) {
  const race = v.goal_type === 'race' || v.race_date !== ''
  return {
    goal_type: v.goal_type,
    activities: v.activities,
    days_per_week: v.days_per_week,
    level: v.level,
    train_time: v.train_time,
    race_name: race ? v.race_name.trim() : '',
    race_date: race && v.race_date ? v.race_date : null,
    race_km: race && v.race_km ? Number(v.race_km) : null,
  }
}

/** Grupo de botones de una sola opción (o varias con `multi`). */
function Choice<T extends string | number>({
  label, options, value, onChange, cols = 2,
}: {
  label: string
  options: { value: T; label: string }[]
  value: T[]
  onChange: (v: T) => void
  cols?: number
}) {
  return (
    <fieldset className="space-y-1.5">
      <legend className="text-caption font-medium text-muted-foreground">{label}</legend>
      <div className={cn('grid gap-2', cols === 2 ? 'grid-cols-2' : cols === 5 ? 'grid-cols-5' : 'grid-cols-4')}>
        {options.map((o) => {
          const on = value.includes(o.value)
          return (
            <button
              key={String(o.value)}
              type="button"
              aria-pressed={on}
              onClick={() => onChange(o.value)}
              className={cn(
                'min-h-11 rounded-md border px-2 text-body transition-colors',
                on ? 'border-foreground bg-foreground text-background' : 'border-input text-muted-foreground hover:text-foreground',
              )}
            >
              {o.label}
            </button>
          )
        })}
      </div>
    </fieldset>
  )
}

export function PlanPrefsFields({
  value, onChange, show = 'all',
}: {
  value: PlanPrefsValue
  onChange: (v: PlanPrefsValue) => void
  show?: 'all' | 'goal' | 'race'
}) {
  const set = (patch: Partial<PlanPrefsValue>) => onChange({ ...value, ...patch })
  const toggle = (a: Activity) => {
    const has = value.activities.includes(a)
    set({ activities: has ? value.activities.filter((x) => x !== a) : [...value.activities, a] })
  }
  const goal = show !== 'race'
  const race = show === 'race' || (show === 'all' && value.goal_type === 'race')
  return (
    <div className="space-y-5">
      {goal ? (
        <>
          <Choice label="Objetivo" options={GOALS} value={[value.goal_type]} onChange={(g) => set({ goal_type: g })} />
          <Choice label="Qué quieres hacer" options={ACTIVITIES} value={value.activities} onChange={toggle} />
          <Choice
            label="Días por semana"
            cols={5}
            options={[2, 3, 4, 5, 6].map((n) => ({ value: n, label: String(n) }))}
            value={[value.days_per_week]}
            onChange={(n) => set({ days_per_week: n })}
          />
          <div className="grid grid-cols-2 gap-3">
            <Field label="Nivel">
              <Select value={value.level} onChange={(e) => set({ level: e.target.value as PlanPrefsValue['level'] })}>
                <option value="new">Empiezo</option>
                <option value="regular">Ya entreno</option>
              </Select>
            </Field>
            <Field label="Hora de entreno">
              <Input type="time" value={value.train_time} onChange={(e) => set({ train_time: e.target.value })} />
            </Field>
          </div>
        </>
      ) : null}
      {race ? (
        <div className="grid grid-cols-2 gap-3">
          <Field label="Carrera" className="col-span-2">
            <Input value={value.race_name} maxLength={80} onChange={(e) => set({ race_name: e.target.value })} placeholder="10K de mi ciudad" />
          </Field>
          <Field label="Distancia">
            <Select value={value.race_km} onChange={(e) => set({ race_km: e.target.value })}>
              <option value="">Elige</option>
              {RACE_DISTANCES.map((r) => <option key={r.km} value={r.km}>{r.label}</option>)}
            </Select>
          </Field>
          <Field label="Fecha">
            <Input type="date" value={value.race_date} onChange={(e) => set({ race_date: e.target.value })} />
          </Field>
        </div>
      ) : null}
    </div>
  )
}

export function prefsFromProfile(p: {
  goal_type: GoalType; activities: Activity[]; days_per_week: number; level: 'new' | 'regular'
  train_time: string; race_name: string; race_date: string | null; race_km: number | null
}): PlanPrefsValue {
  const km = p.race_km ? RACE_DISTANCES.find((r) => Math.abs(Number(r.km) - (p.race_km ?? 0)) < 0.2)?.km ?? String(p.race_km) : ''
  return {
    goal_type: p.goal_type,
    activities: p.activities.length ? p.activities : ['run', 'strength'],
    days_per_week: p.days_per_week,
    level: p.level,
    train_time: p.train_time,
    race_name: p.race_name,
    race_date: p.race_date ?? '',
    race_km: km,
  }
}
