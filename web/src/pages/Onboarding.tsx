import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { ArrowLeft, Loader2 } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import type { Profile } from '@/lib/types'
import { todayISO } from '@/lib/format'
import { BRAND } from '@/brand'
import { Button } from '@/components/ui/button'
import { Field, Input, Select } from '@/components/ui/input'
import { GridGlow } from '@/components/art/GridGlow'
import { Mark } from '@/components/art/Logo'
import { cn } from '@/lib/utils'
import { PlanPrefsFields, prefsFromProfile, prefsPayload, prefsValid, type PlanPrefsValue } from '@/components/PlanPrefs'

/** Primer arranque de una cuenta: lo mínimo para que el motor calcule su plan, su energía y su
 *  proteína, y la meta que quiere perseguir. Todo se cambia luego en Ajustes. */
type Draft = {
  name: string
  birth_date: string
  sex: string
  height_cm: string
  weight_kg: string
  target_weight_kg: string
  goal: string
  goal_date: string
}

const STEPS = ['Tú', 'Cuerpo', 'Plan', 'Meta'] as const

const num = (s: string) => Number(s.replace(',', '.'))

export default function OnboardingPage({ onDone }: { onDone: (skipped: boolean) => void }) {
  const [profile, setProfile] = useState<Profile | null>(null)
  const [step, setStep] = useState(0)
  const [busy, setBusy] = useState(false)
  const [d, setD] = useState<Draft>({
    name: '', birth_date: '', sex: 'male', height_cm: '', weight_kg: '', target_weight_kg: '', goal: '', goal_date: '',
  })
  const [prefs, setPrefs] = useState<PlanPrefsValue>({
    goal_type: 'fitness', activities: ['run', 'strength'], days_per_week: 3, level: 'new', train_time: '18:30',
    race_name: '', race_date: '', race_km: '',
  })
  const set = (k: keyof Draft) => (e: { target: { value: string } }) => setD({ ...d, [k]: e.target.value })

  useEffect(() => {
    api.get<Profile>('/profile').then((p) => {
      setProfile(p)
      setD((x) => ({ ...x, name: p.name, sex: p.sex, birth_date: p.birth_date ?? '' }))
      setPrefs(prefsFromProfile(p))
    }).catch(() => {})
  }, [])

  const valid = [
    d.name.trim().length > 0,
    num(d.height_cm) >= 120 && num(d.height_cm) <= 230 && num(d.weight_kg) >= 30 && num(d.target_weight_kg) >= 30,
    prefsValid(prefs),
    true,
  ]

  async function finish() {
    if (!profile) return
    setBusy(true)
    try {
      const weight = num(d.weight_kg)
      const target = num(d.target_weight_kg)
      await api.put('/profile', {
        ...profile,
        name: d.name.trim(),
        birth_date: d.birth_date || null,
        sex: d.sex,
        height_cm: num(d.height_cm),
        start_weight_kg: weight,
        target_weight_kg: target,
        ...prefsPayload(prefs),
      })
      await api.post('/weights', { kg: weight, day: todayISO() })
      if (d.goal.trim()) await api.post('/goals', { title: d.goal.trim(), horizon: 'main', deadline: d.goal_date || null })
      if (Math.abs(target - weight) >= 1) {
        await api.post('/goals', {
          title: `Llegar a ${String(target).replace('.', ',')} kg`, horizon: 'main',
          metric_name: 'Peso', metric_unit: 'kg', metric_start: weight, metric_target: target, metric_current: weight,
        })
      }
      onDone(false)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Error')
    } finally {
      setBusy(false)
    }
  }

  function next(e: FormEvent) {
    e.preventDefault()
    if (!valid[step]) return
    if (step < STEPS.length - 1) setStep(step + 1)
    else void finish()
  }

  return (
    <main className="relative flex min-h-dvh flex-col items-center justify-center overflow-hidden px-6 py-10">
      <GridGlow width={1200} height={900} cell={32} className="absolute inset-0 -z-10 h-full w-full text-border" />
      <div className="w-full max-w-md">
        <div className="mb-8 flex items-center gap-3">
          <Mark className="size-8" />
          <ol className="flex flex-1 gap-1.5" aria-label="Pasos">
            {STEPS.map((s, i) => (
              <li key={s} className="flex-1" aria-current={i === step ? 'step' : undefined}>
                <span className={cn('block h-1 rounded-full', i <= step ? 'bg-foreground' : 'bg-muted')} aria-hidden />
                <span className="sr-only">{`Paso ${i + 1} de ${STEPS.length}: ${s}`}</span>
              </li>
            ))}
          </ol>
        </div>

        <form onSubmit={next} className="space-y-6">
          {step === 0 ? (
            <Step title={`Te damos la bienvenida a ${BRAND.name.toLowerCase()}.`} lead="Cuatro pasos y tienes tu plan de cada día. Todo se cambia luego en Ajustes.">
              <Field label="Cómo te llamas"><Input autoFocus value={d.name} onChange={set('name')} autoComplete="given-name" /></Field>
            </Step>
          ) : null}

          {step === 1 ? (
            <Step title="Tu punto de partida" lead="Con esto se calcula tu gasto de energía.">
              <div className="grid grid-cols-2 gap-3">
                <Field label="Altura (cm)"><Input autoFocus inputMode="decimal" value={d.height_cm} onChange={set('height_cm')} /></Field>
                <Field label="Sexo (fórmula de gasto)"><Select value={d.sex} onChange={set('sex')}><option value="male">Hombre</option><option value="female">Mujer</option></Select></Field>
                <Field label="Peso hoy (kg)"><Input inputMode="decimal" value={d.weight_kg} onChange={set('weight_kg')} /></Field>
                <Field label="Peso objetivo (kg)"><Input inputMode="decimal" value={d.target_weight_kg} onChange={set('target_weight_kg')} /></Field>
                <Field label="Nacimiento" className="col-span-2"><Input type="date" value={d.birth_date} onChange={set('birth_date')} /></Field>
              </div>
            </Step>
          ) : null}

          {step === 2 ? (
            <Step title="Tu plan" lead="Con esto se monta tu semana de entrenos y tu comida.">
              <PlanPrefsFields value={prefs} onChange={setPrefs} />
            </Step>
          ) : null}

          {step === 3 ? (
            <Step title="Tu meta" lead="Lo que quieres conseguir, en una frase. Opcional.">
              <div className="grid grid-cols-2 gap-3">
                <Field label="Meta" className="col-span-2"><Input autoFocus value={d.goal} maxLength={160} onChange={set('goal')} placeholder="Correr 10 km sin parar" /></Field>
                <Field label="Para cuándo" className="col-span-2"><Input type="date" value={d.goal_date} onChange={set('goal_date')} /></Field>
              </div>
            </Step>
          ) : null}

          <div className="flex items-center gap-2">
            {step > 0 ? <Button type="button" variant="ghost" size="icon" aria-label="Paso anterior" onClick={() => setStep(step - 1)}><ArrowLeft /></Button> : null}
            <Button className="flex-1" disabled={!valid[step] || busy || !profile}>
              {busy ? <Loader2 className="animate-spin" /> : null}
              {step < STEPS.length - 1 ? 'Seguir' : 'Ver lo que toca hoy'}
            </Button>
          </div>
          <button type="button" onClick={() => onDone(true)} className="block w-full text-center text-caption text-muted-foreground hover:text-foreground">
            Saltar por ahora
          </button>
        </form>
      </div>
    </main>
  )
}

function Step({ title, lead, children }: { title: string; lead: string; children: ReactNode }) {
  return (
    <fieldset className="space-y-5">
      <legend className="sr-only">{title}</legend>
      <div>
        <h1 className="text-title font-semibold tracking-[-0.02em]">{title}</h1>
        <p className="mt-2 text-body text-muted-foreground">{lead}</p>
      </div>
      {children}
    </fieldset>
  )
}
