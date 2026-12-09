import { useEffect, useState, type FormEvent } from 'react'
import { ArrowDown, ArrowUp, Check, ChevronDown, Copy, Download, Loader2, Mail, Plus, Share2, SlidersHorizontal, Trash2, UserPlus } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useApi } from '@/lib/hooks'
import type { AgentRun, AiStatus, Automations, ChecklistItem, ChecklistKind, Profile, Training, WorkBlock } from '@/lib/types'
import { fmtNum } from '@/lib/format'
import { Button } from '@/components/ui/button'
import { Field, Input, Select, Textarea } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { Badge } from '@/components/ui/badge'
import { PageHeader, Section } from '@/components/ui/page'
import { Skeleton } from '@/components/ui/skeleton'
import { PlanPrefsFields, prefsFromProfile, prefsPayload, prefsValid, type PlanPrefsValue } from '@/components/PlanPrefs'
import { useMe } from '@/lib/me'
import { fmtDay } from '@/lib/format'

const errMsg = (e: unknown) => (e instanceof Error ? e.message : 'Error')

const KIND_LABELS: Record<ChecklistKind, string> = {
  manual: 'Manual',
  training: 'Auto · entreno',
  kcal: 'Auto · energía',
  protein: 'Auto · proteína',
  sleep: 'Sueño',
  alcohol: 'Sin alcohol',
}
// Espejo de DEFAULT_WEIGHTS en engine/compliance.py: lo que pesa cada tipo si no se cambia.
const DEFAULT_WEIGHT: Record<ChecklistKind, number> = { training: 3, kcal: 2, protein: 2, sleep: 2, alcohol: 1, manual: 1 }

export default function SettingsPage() {
  const me = useMe()
  return (
    <div>
      <PageHeader title="Ajustes" />
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="min-w-0 space-y-6">
          <ProfileCard />
          <PlanCard />
          <ReferenceRaceCard />
          <ChecklistEditor />
        </div>
        <div className="min-w-0 space-y-6">
          <AccountCard />
          <AutomationsCard />
          {me?.is_admin ? <InvitesCard /> : null}
          <EmailsCard />
          {me?.is_admin ? <ServerCard /> : null}
          <DataCard />
          <AgentRunsCard />
        </div>
      </div>
    </div>
  )
}

// ----------------------------------------------------------------------------- perfil

function scheduleToText(blocks: WorkBlock[]): string {
  return blocks.map((b) => `${b.from ?? '-'} ${b.until ?? '-'} ${b.start}-${b.end} ${b.label ?? ''}`.trim()).join('\n')
}

/** Una línea por tramo: "desde hasta HH:MM-HH:MM etiqueta"; "-" = sin fecha. */
function parseSchedule(text: string): WorkBlock[] {
  return text.split('\n').map((l) => l.trim()).filter(Boolean).map((line) => {
    const [from = '', until = '', hours = '', ...label] = line.split(/\s+/)
    const m = hours.match(/^(\d{2}:\d{2})-(\d{2}:\d{2})$/)
    const okDate = (d: string) => d === '-' || /^\d{4}-\d{2}-\d{2}$/.test(d)
    if (!m || !m[1] || !m[2] || !okDate(from) || !okDate(until)) throw new Error(`Horario no válido: "${line}"`)
    return {
      from: from === '-' ? undefined : from,
      until: until === '-' ? undefined : until,
      start: m[1],
      end: m[2],
      label: label.join(' ') || undefined,
    }
  })
}

function ProfileCard() {
  const { data, loading } = useApi<Profile>('/profile')
  const [p, setP] = useState<Profile | null>(null)
  const [schedule, setSchedule] = useState('')
  useEffect(() => {
    if (data) { setP(data); setSchedule(scheduleToText(data.work_schedule)) }
  }, [data])
  if (loading || !p) return <Skeleton className="h-[25rem]" />

  async function save(e: FormEvent) {
    e.preventDefault()
    if (!p) return
    try {
      const { name, birth_date, sex, height_cm, start_weight_kg, target_weight_kg, notes } = p
      await api.put('/profile', {
        name, birth_date, sex, height_cm, start_weight_kg, target_weight_kg, notes,
        ...(p.program === 'general' ? {} : { work_schedule: parseSchedule(schedule) }),
      })
      toast.success('Guardado')
    } catch (err) { toast.error(errMsg(err)) }
  }
  const num = (k: 'height_cm' | 'start_weight_kg' | 'target_weight_kg') => (e: React.ChangeEvent<HTMLInputElement>) =>
    setP({ ...p, [k]: Number(e.target.value.replace(',', '.')) })

  return (
    <Section id="perfil" title="Perfil">
      <form onSubmit={save} className="space-y-4">
        <div className="grid grid-cols-2 gap-3">
          <Field label="Nombre"><Input value={p.name} onChange={(e) => setP({ ...p, name: e.target.value })} /></Field>
          <Field label="Nacimiento"><Input type="date" value={p.birth_date ?? ''} onChange={(e) => setP({ ...p, birth_date: e.target.value || null })} /></Field>
          <Field label="Altura (cm)"><Input inputMode="decimal" value={p.height_cm} onChange={num('height_cm')} /></Field>
          <Field label="Sexo"><Select value={p.sex} onChange={(e) => setP({ ...p, sex: e.target.value })}><option value="male">Hombre</option><option value="female">Mujer</option></Select></Field>
          <Field label="Peso inicial (kg)"><Input inputMode="decimal" value={p.start_weight_kg} onChange={num('start_weight_kg')} /></Field>
          <Field label="Peso objetivo (kg)"><Input inputMode="decimal" value={p.target_weight_kg} onChange={num('target_weight_kg')} /></Field>
        </div>
        <More label={p.program === 'general' ? 'Notas' : 'Horario y notas'}>
          {p.program === 'general' ? null : (
            <Field label="Horario de trabajo">
              <Textarea rows={3} value={schedule} onChange={(e) => setSchedule(e.target.value)} className="font-mono text-caption" placeholder={'- - 09:00-18:00 Trabajo'} />
            </Field>
          )}
          <Field label="Notas para la revisión">
            <Textarea rows={3} value={p.notes} onChange={(e) => setP({ ...p, notes: e.target.value })} placeholder="Lesiones, preferencias…" />
          </Field>
        </More>
        <Button className="w-full">Guardar</Button>
      </form>
    </Section>
  )
}

// ----------------------------------------------------------------------------- plan general

function PlanCard() {
  const { data, setData } = useApi<Profile>('/profile')
  const [v, setV] = useState<PlanPrefsValue | null>(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { if (data) setV(prefsFromProfile(data)) }, [data])
  if (!data || !v || data.program !== 'general') return null

  async function save(e: FormEvent) {
    e.preventDefault()
    if (!data || !v) return
    setBusy(true)
    try {
      const p = await api.put<Profile>('/profile', prefsPayload(v))
      setData(p)
      toast.success('Plan actualizado')
    } catch (err) { toast.error(errMsg(err)) } finally { setBusy(false) }
  }
  return (
    <Section id="plan" title="Tu plan">
      <form onSubmit={save} className="space-y-5">
        <PlanPrefsFields value={v} onChange={setV} />
        <Button className="w-full" disabled={busy || !prefsValid(v)}>{busy ? <Loader2 className="animate-spin" /> : null}Guardar y rehacer plan</Button>
      </form>
    </Section>
  )
}

// ----------------------------------------------------------------------------- cuenta

function AccountCard() {
  const me = useMe()
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [busy, setBusy] = useState<'account' | 'password' | null>(null)
  useEffect(() => { if (me) { setName(me.name); setEmail(me.email) } }, [me])
  if (!me) return <Skeleton className="h-[14rem]" />

  async function saveAccount(e: FormEvent) {
    e.preventDefault()
    setBusy('account')
    try {
      await api.put('/auth/account', { name: name.trim(), email: email.trim() })
      toast.success('Guardado')
    } catch (err) { toast.error(errMsg(err)) } finally { setBusy(null) }
  }
  async function savePassword(e: FormEvent) {
    e.preventDefault()
    setBusy('password')
    try {
      await api.post('/auth/password', { current, new: next })
      setCurrent(''); setNext('')
      toast.success('Contraseña cambiada')
    } catch (err) { toast.error(errMsg(err)) } finally { setBusy(null) }
  }
  return (
    <Section id="cuenta" title="Cuenta" actions={<span className="truncate font-mono text-caption text-muted-foreground">{me.username}</span>}>
      <form onSubmit={saveAccount} className="space-y-3">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Nombre"><Input value={name} maxLength={60} onChange={(e) => setName(e.target.value)} /></Field>
          <Field label="Email (resumen diario)"><Input type="email" inputMode="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="opcional" /></Field>
        </div>
        <Button variant="secondary" className="w-full" disabled={busy !== null || !name.trim()}>Guardar</Button>
      </form>
      <More label="Cambiar contraseña">
        <form onSubmit={savePassword} className="space-y-3">
          <input type="text" autoComplete="username" value={me.username} readOnly hidden />
          <Field label="Actual"><Input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} /></Field>
          <Field label="Nueva (8 o más)"><Input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} /></Field>
          <Button variant="secondary" className="w-full" disabled={busy !== null || !current || next.length < 8}>Cambiar</Button>
        </form>
      </More>
    </Section>
  )
}

function AutomationsCard() {
  const me = useMe()
  const [a, setA] = useState<Automations | null>(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { if (me) setA(me.automations) }, [me])
  if (!me || !a) return <Skeleton className="h-[9rem]" />

  async function save(next: Automations) {
    setA(next)
    setBusy(true)
    try {
      await api.put('/auth/automations', next)
      toast.success('Guardado')
    } catch (err) { toast.error(errMsg(err)) } finally { setBusy(false) }
  }
  const rows: { key: 'morning' | 'evening'; label: string }[] = [
    { key: 'morning', label: 'Email de la mañana' },
    { key: 'evening', label: 'Email de la noche' },
  ]
  return (
    <Section id="automatizaciones" title="Automatizaciones" actions={!me.email ? <span className="text-caption text-subtle">sin email</span> : null}>
      <div className="divide-y">
        {rows.map(({ key, label }) => {
          const on = a[`${key}_email`]
          const time = a[`${key}_time`]
          return (
            <div key={key} className="flex items-center justify-between gap-3 py-2.5">
              <span className="text-body">{label}</span>
              <div className="flex items-center gap-3">
                <Input type="time" aria-label={`Hora del ${label.toLowerCase()}`} className="h-9 w-28" value={time} disabled={busy}
                  onChange={(e) => setA({ ...a, [`${key}_time`]: e.target.value })}
                  onBlur={(e) => { if (/^\d{2}:\d{2}$/.test(e.target.value) && e.target.value !== me.automations[`${key}_time`]) void save({ ...a, [`${key}_time`]: e.target.value }) }} />
                <Switch aria-label={label} checked={on} disabled={busy} onCheckedChange={(v) => void save({ ...a, [`${key}_email`]: v })} />
              </div>
            </div>
          )
        })}
      </div>
    </Section>
  )
}

interface AdminUsers {
  users: { id: number; username: string | null; name: string; is_admin: boolean; created_at: string; last_login_at: string | null }[]
  invites: { id: number; expires_at: string }[]
}

function InvitesCard() {
  const { data, reload } = useApi<AdminUsers>('/admin/users')
  const [link, setLink] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const [busy, setBusy] = useState(false)

  async function create() {
    setBusy(true)
    try {
      const r = await api.post<{ url: string }>('/admin/invites')
      setLink(r.url); setCopied(false)
      void reload()
    } catch (err) { toast.error(errMsg(err)) } finally { setBusy(false) }
  }
  async function copy() {
    if (!link) return
    try { await navigator.clipboard.writeText(link); setCopied(true) } catch { toast.error('No se pudo copiar') }
  }
  async function share() {
    if (!link) return
    try { await navigator.share({ title: 'Invitación', url: link }) } catch { /* cancelado */ }
  }
  async function cancel(id: number) {
    await api.del(`/admin/invites/${id}`)
    void reload()
  }
  const canShare = typeof navigator !== 'undefined' && 'share' in navigator
  return (
    <Section id="cuentas" title="Cuentas" description="Cada cuenta solo ve sus datos.">
      {data ? (
        <ul className="divide-y text-body">
          {data.users.map((u) => (
            <li key={u.id} className="flex items-center justify-between gap-3 py-2">
              <span className="min-w-0 truncate">{u.name || u.username}<span className="ml-2 font-mono text-caption text-muted-foreground">{u.username}</span></span>
              <span className="shrink-0 text-caption text-muted-foreground">{u.is_admin ? 'admin' : u.last_login_at ? `entró ${fmtDay(u.last_login_at.slice(0, 10), { day: 'numeric', month: 'short' })}` : 'sin entrar'}</span>
            </li>
          ))}
        </ul>
      ) : <Skeleton className="h-16" />}
      {link ? (
        <div className="mt-4 space-y-2">
          <Input readOnly value={link} onFocus={(e) => e.currentTarget.select()} className="font-mono text-caption" aria-label="Enlace de invitación" />
          <div className="grid grid-cols-2 gap-2">
            <Button type="button" variant="secondary" onClick={copy}>{copied ? <Check /> : <Copy />}{copied ? 'Copiado' : 'Copiar'}</Button>
            {canShare ? <Button type="button" variant="secondary" onClick={share}><Share2 />Compartir</Button> : null}
          </div>
          <p className="text-caption text-subtle">Un solo uso, caduca en 7 días.</p>
        </div>
      ) : null}
      <Button type="button" className="mt-4 w-full" onClick={create} disabled={busy}>{busy ? <Loader2 className="animate-spin" /> : <UserPlus />}Invitar a alguien</Button>
      {data && data.invites.length > 0 ? (
        <ul className="mt-3 space-y-1 text-caption text-muted-foreground">
          {data.invites.map((i) => (
            <li key={i.id} className="flex items-center justify-between">
              <span>Invitación sin usar · caduca {fmtDay(i.expires_at.slice(0, 10), { day: 'numeric', month: 'short' })}</span>
              <button type="button" onClick={() => cancel(i.id)} className="rounded px-2 py-1 hover:bg-muted hover:text-foreground">Anular</button>
            </li>
          ))}
        </ul>
      ) : null}
    </Section>
  )
}

// ----------------------------------------------------------------------------- marca de referencia

const DISTANCES = [
  { km: 5, label: '5 km' },
  { km: 10, label: '10 km' },
  { km: 21.0975, label: 'Media maratón' },
  { km: 42.195, label: 'Maratón' },
]

function parseTime(t: string): number | null {
  const parts = t.trim().split(':').map(Number)
  if (parts.some((n) => isNaN(n)) || parts.length < 2 || parts.length > 3) return null
  const [h, m, s] = parts.length === 3 ? parts : [0, ...parts]
  return (h ?? 0) * 3600 + (m ?? 0) * 60 + (s ?? 0)
}

function fmtTime(s: number): string {
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = s % 60
  return `${h}:${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}`
}

function ReferenceRaceCard() {
  const profile = useApi<Profile>('/profile')
  const training = useApi<Training>('/training')
  const [km, setKm] = useState('21.0975')
  const [time, setTime] = useState('')
  const [date, setDate] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    const p = profile.data
    if (p?.ref_race_km) {
      setKm(String(p.ref_race_km))
      setTime(p.ref_race_time_s ? fmtTime(p.ref_race_time_s) : '')
      setDate(p.ref_race_date ?? '')
    }
  }, [profile.data])

  async function save(e: FormEvent) {
    e.preventDefault()
    const secs = parseTime(time)
    if (!profile.data || secs === null) { toast.error('Tiempo no válido: usa h:mm:ss'); return }
    setBusy(true)
    try {
      await api.put('/profile', { ref_race_km: Number(km), ref_race_time_s: secs, ref_race_date: date || null })
      toast.success('Ritmos recalculados')
      profile.reload(); training.reload()
    } catch (err) { toast.error(errMsg(err)) } finally { setBusy(false) }
  }

  const paces = training.data?.paces
  return (
    <Section
      id="marca"
      title="Marca de referencia"
      actions={paces ? <Badge>VDOT {fmtNum(paces.vdot, 1)}</Badge> : null}
    >
      <form onSubmit={save} className="space-y-4">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          <Field label="Distancia">
            <Select value={km} onChange={(e) => setKm(e.target.value)}>
              {DISTANCES.map((d) => <option key={d.km} value={String(d.km)}>{d.label}</option>)}
            </Select>
          </Field>
          <Field label="Tiempo"><Input value={time} onChange={(e) => setTime(e.target.value)} placeholder="1:43:00" inputMode="numeric" className="tabular" /></Field>
          <Field label="Fecha" className="col-span-2 sm:col-span-1"><Input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></Field>
        </div>
        {paces ? (
          <p className="tabular text-caption text-muted-foreground">
            Suave {paces.easy} · maratón {paces.marathon} · umbral {paces.threshold} · series {paces.interval}
          </p>
        ) : null}
        <Button className="w-full" disabled={busy || !time}>{busy ? <Loader2 className="animate-spin" /> : null}Guardar</Button>
      </form>
    </Section>
  )
}

// ----------------------------------------------------------------------------- checklist

function ChecklistEditor() {
  const { data, reload } = useApi<ChecklistItem[]>('/checklist')
  const [label, setLabel] = useState('')
  const [open, setOpen] = useState<number | null>(null)

  async function call(fn: () => Promise<unknown>) {
    try { await fn(); reload() } catch (e) { toast.error(errMsg(e)) }
  }
  async function add(e: FormEvent) {
    e.preventDefault()
    if (!label.trim()) return
    await call(() => api.post('/checklist', { label, kind: 'manual' }))
    setLabel('')
  }
  function update(item: ChecklistItem, patch: Partial<ChecklistItem>) {
    const next = { ...item, ...patch }
    void call(() => api.put(`/checklist/${item.id}`, { label: next.label, kind: next.kind, active: next.active, active_until: next.active_until, weight: next.weight }))
  }
  function move(idx: number, dir: -1 | 1) {
    if (!data) return
    const ids = data.map((i) => i.id)
    const j = idx + dir
    const a = ids[idx]
    const b = ids[j]
    if (a === undefined || b === undefined) return
    ids[idx] = b
    ids[j] = a
    void call(() => api.post('/checklist/reorder', { ids }))
  }
  function remove(item: ChecklistItem) {
    if (!confirm(`¿Borrar «${item.label}» y su historial?`)) return
    void call(() => api.del(`/checklist/${item.id}`))
  }

  return (
    <Section id="checklist" title="Checklist">
      <ul className="divide-y">
        {data?.map((item, idx) => (
          <li key={item.id} className="py-2.5">
            <div className="flex items-center gap-2">
              <Switch checked={item.active} onCheckedChange={(v) => update(item, { active: v })} aria-label={`${item.label}: activo`} />
              <Input
                defaultValue={item.label}
                aria-label="Texto del ítem"
                onBlur={(e) => { if (e.target.value !== item.label && e.target.value.trim()) update(item, { label: e.target.value }) }}
                className="h-8 min-w-0 flex-1 text-body"
              />
              <Input
                aria-label={`${item.label}: peso`}
                title="Peso en la puntuación"
                inputMode="decimal"
                defaultValue={item.weight ?? ''}
                placeholder={`×${DEFAULT_WEIGHT[item.kind]}`}
                onBlur={(e) => {
                  const v = e.target.value.trim() === '' ? null : Number(e.target.value.replace(',', '.'))
                  if (v !== item.weight && (v === null || !isNaN(v))) update(item, { weight: v })
                }}
                className="tabular h-8 w-14 text-center text-caption"
              />
              <Button variant="ghost" size="icon" aria-label={`Más opciones de ${item.label}`} aria-expanded={open === item.id} onClick={() => setOpen(open === item.id ? null : item.id)}><SlidersHorizontal /></Button>
            </div>
            {open === item.id ? (
              <div className="animate-enter mt-2 flex flex-wrap items-center gap-2 pl-11">
                <Select aria-label={`${item.label}: tipo`} value={item.kind} onChange={(e) => update(item, { kind: e.target.value as ChecklistKind })} className="h-8 w-36 text-caption">
                  {Object.entries(KIND_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </Select>
                <Input aria-label={`${item.label}: activo hasta`} type="date" value={item.active_until ?? ''} title="Activo hasta" onChange={(e) => update(item, { active_until: e.target.value || null })} className="h-8 w-36 text-caption" />
                <div className="flex">
                  <Button variant="ghost" size="icon" aria-label={`Subir ${item.label}`} onClick={() => move(idx, -1)}><ArrowUp /></Button>
                  <Button variant="ghost" size="icon" aria-label={`Bajar ${item.label}`} onClick={() => move(idx, 1)}><ArrowDown /></Button>
                  <Button variant="ghost" size="icon" aria-label={`Borrar ${item.label}`} onClick={() => remove(item)}><Trash2 /></Button>
                </div>
              </div>
            ) : null}
          </li>
        ))}
      </ul>
      <form onSubmit={add} className="mt-3 flex gap-2">
        <Input aria-label="Nuevo hábito" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Nuevo hábito" />
        <Button variant="secondary" disabled={!label.trim()}><Plus />Añadir</Button>
      </form>
    </Section>
  )
}

// ----------------------------------------------------------------------------- datos

function DataCard() {
  return (
    <Button asChild variant="secondary" className="w-full">
      <a href="/api/export" download><Download />Exportar mis datos</a>
    </Button>
  )
}

// ----------------------------------------------------------------------------- emails

function EmailsCard() {
  const { data: status } = useApi<AiStatus>('/ai/status')
  const [busy, setBusy] = useState<string | null>(null)
  async function send(kind: 'morning' | 'evening') {
    setBusy(kind)
    try {
      await api.post(`/emails/${kind}/send`)
      toast.success('Email enviado')
    } catch (e) { toast.error(errMsg(e)) } finally { setBusy(null) }
  }
  return (
    <Section id="emails" title="Emails" description="Enviar ahora">
      <div className="flex flex-wrap gap-2">
        <Badge variant={status?.available ? 'good' : 'warn'}>IA: {status ? (status.available ? 'disponible' : status.detail) : '…'}</Badge>
        <Badge variant={status?.smtp_configured ? 'good' : 'warn'}>Correo: {status?.smtp_configured ? 'configurado' : 'sin configurar'}</Badge>
      </div>
      <div className="mt-4 grid grid-cols-2 gap-2">
        <Button variant="secondary" onClick={() => send('morning')} disabled={!!busy}>{busy === 'morning' ? <Loader2 className="animate-spin" /> : <Mail />}Mañana</Button>
        <Button variant="secondary" onClick={() => send('evening')} disabled={!!busy}>{busy === 'evening' ? <Loader2 className="animate-spin" /> : <Mail />}Revisión</Button>
      </div>
    </Section>
  )
}

// ----------------------------------------------------------------------------- servidor

interface DeployStatus {
  status: string; autodeploy: boolean; checked_at?: string; head?: string; subject?: string
  deployed_at?: string; failed?: string; error?: string; detail?: string; branch?: string
}

const DEPLOY_LABEL: Record<string, [string, 'good' | 'warn' | 'bad' | 'default']> = {
  ok: ['Actualizado', 'good'],
  up_to_date: ['Al día', 'good'],
  waiting: ['Esperando merge a main', 'warn'],
  blocked: ['Bloqueado', 'bad'],
  rolled_back: ['Falló: versión anterior', 'bad'],
  unknown: ['Manual', 'default'],
}

function ServerCard() {
  const { data, reload } = useApi<DeployStatus>('/system/deploy')
  const [busy, setBusy] = useState<'update' | 'restart' | null>(null)
  async function send(what: 'update' | 'restart') {
    setBusy(what)
    try {
      await api.post(`/system/${what}`)
      toast.success(what === 'update' ? 'Buscando actualización' : 'Reiniciando')
      setTimeout(() => { void reload() }, what === 'update' ? 20000 : 8000)
    } catch (e) {
      toast.error(errMsg(e))
    } finally {
      setBusy(null)
    }
  }
  const [label, tone] = DEPLOY_LABEL[data?.status ?? 'unknown'] ?? [data?.status ?? '—', 'default']
  return (
    <Section id="servidor" title="Servidor" actions={<Badge variant={tone}>{label}</Badge>}>
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5 text-caption">
        <dt className="text-muted-foreground">Versión</dt><dd className="truncate font-mono">{data?.head ?? '—'}{data?.subject ? ` · ${data.subject}` : ''}</dd>
        {data?.deployed_at ? (<><dt className="text-muted-foreground">Desplegado</dt><dd>{data.deployed_at.replace('T', ' ')}</dd></>) : null}
        {data?.error ? (<><dt className="text-muted-foreground">Error</dt><dd className="break-words text-bad">{data.failed}: {data.error}</dd></>) : null}
      </dl>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button variant="outline" size="sm" disabled={busy !== null} onClick={() => send('update')}>
          {busy === 'update' ? <Loader2 className="animate-spin" /> : null}Buscar actualización
        </Button>
        <Button variant="ghost" size="sm" disabled={busy !== null} onClick={() => send('restart')}>
          {busy === 'restart' ? <Loader2 className="animate-spin" /> : null}Reiniciar
        </Button>
      </div>
    </Section>
  )
}

// ----------------------------------------------------------------------------- agentes

function AgentRunsCard() {
  const { data } = useApi<AgentRun[]>('/agents/runs?limit=30')
  const [open, setOpen] = useState<number | null>(null)
  return (
    <More label={`Llamadas a la IA${data?.length ? ` (${data.length})` : ''}`} boxed>
      {!data?.length ? <p className="text-body text-subtle">Ninguna.</p> : (
        <ul className="divide-y text-body">
          {data.map((r) => (
            <li key={r.id} className="py-2">
              <button type="button" aria-expanded={open === r.id} className="flex w-full items-center gap-2 text-left" onClick={() => setOpen(open === r.id ? null : r.id)}>
                <span className={`size-1.5 shrink-0 rounded-full ${r.ok ? 'bg-good' : 'bg-bad'}`} aria-hidden />
                <span className="sr-only">{r.ok ? 'Correcta' : 'Con error'}</span>
                <span className="font-medium">{r.agent}</span>
                <span className="min-w-0 flex-1 truncate text-caption text-muted-foreground">{r.input_summary}</span>
                <span className="tabular shrink-0 text-caption text-subtle">
                  {(r.duration_ms / 1000).toFixed(1)} s{r.cost_usd ? ` · ${r.cost_usd.toFixed(3)} $` : ''}
                </span>
              </button>
              {open === r.id ? (
                <pre className="mt-2 max-h-72 overflow-auto rounded-md bg-muted p-3 font-mono text-caption leading-relaxed text-muted-foreground">
                  {new Date(r.started_at).toLocaleString('es-ES')} · intentos: {r.attempts}{'\n'}
                  {r.error ? `ERROR: ${r.error}\n` : ''}{JSON.stringify(r.output, null, 2)}
                </pre>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </More>
  )
}

/** Bloque plegado: lo que se usa poco no ocupa pantalla. */
function More({ label, children, boxed }: { label: string; children: React.ReactNode; boxed?: boolean }) {
  const [open, setOpen] = useState(false)
  return (
    <div className={boxed ? 'animate-enter rounded-lg border bg-card px-5 py-3' : undefined}>
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex w-full items-center justify-between gap-2 py-1 text-caption text-muted-foreground transition-colors hover:text-foreground">
        {label}
        <ChevronDown className={`size-4 transition-transform duration-200 ${open ? 'rotate-180' : ''}`} aria-hidden />
      </button>
      {open ? <div className="animate-enter mt-3 space-y-4">{children}</div> : null}
    </div>
  )
}
