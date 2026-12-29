import { useState, type ReactNode } from 'react'
import { Ban, Flag, MessageSquare, ShieldCheck } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useApi } from '@/lib/hooks'
import type {
  CommunityBlock, CommunityIntro, CommunityIntros, CommunityMatches, CommunityMessage, CommunityOverview, CommunityProfile, IntroStatus,
} from '@/lib/types'
import { fmtShort } from '@/lib/format'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Field, Input, Select, Textarea } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { Dialog, DialogContent } from '@/components/ui/dialog'
import { EmptyState, ErrorState, PageHeader, PageSkeleton, Section } from '@/components/ui/page'
import { cn } from '@/lib/utils'

// Comunidad (docs/COMMUNITY.md). Aquí no hay nadie inventado: todo lo que se ve sale de perfiles
// reales que han dicho que sí. Con pocos perfiles en tu ciudad solo se ve un recuento.

const STATUS: Record<IntroStatus, { label: string; variant: 'default' | 'good' | 'warn' | 'bad' | 'accent' }> = {
  pending: { label: 'pendiente', variant: 'warn' },
  accepted: { label: 'aceptada', variant: 'good' },
  declined: { label: 'rechazada', variant: 'default' },
  closed: { label: 'cerrada', variant: 'default' },
}

const errMsg = (e: unknown) => (e instanceof Error ? e.message : 'Error')

export default function CommunityPage() {
  const { data, error, reload } = useApi<CommunityOverview>('/community')
  if (error) return <ErrorState message={error} onRetry={reload} />
  if (!data) return <PageSkeleton blocks={3} />
  return (
    <div>
      <PageHeader
        eyebrow="Comunidad"
        title="Entrena acompañado"
        subtitle="Opcional. Solo con gente de tu ciudad."
      />
      {data.profile ? <Joined overview={data} profile={data.profile} onChange={reload} /> : <OptIn overview={data} onJoin={reload} />}
    </div>
  )
}

// ------------------------------------------------------------------ alta

function OptIn({ overview, onJoin }: { overview: CommunityOverview; onJoin: () => void }) {
  const [editing, setEditing] = useState(false)
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <Section title="Qué ven los demás">
        <ul className="space-y-2 text-body">
          <li>Un alias, no tu nombre</li>
          <li>Tu ciudad, nunca tu ubicación</li>
          <li>Tu ritmo suave en una banda (<span className="tabular">{overview.defaults.pace_label}</span>)</li>
          <li>Tu carrera, horarios y disciplinas</li>
        </ul>
        <p className="mt-4 text-caption text-muted-foreground">Nada de peso, comidas ni sueño. Lo borras cuando quieras.</p>
        <Button className="mt-5" onClick={() => setEditing(true)}>Crear mi perfil</Button>
      </Section>
      <SafetyNotes />
      <ProfileDialog open={editing} overview={overview} profile={null} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); onJoin() }} />
    </div>
  )
}

// ------------------------------------------------------------------ con perfil

function Joined({ overview, profile, onChange }: { overview: CommunityOverview; profile: CommunityProfile; onChange: () => void }) {
  const [editing, setEditing] = useState(false)
  const [chat, setChat] = useState<CommunityIntro | null>(null)
  const matches = useApi<CommunityMatches>('/community/matches', [profile])
  const intros = useApi<CommunityIntros>('/community/intros', [profile])
  const blocks = useApi<CommunityBlock[]>('/community/blocks', [profile])
  const refresh = () => { void matches.reload(); void intros.reload(); void blocks.reload() }

  async function toggleVisible(visible: boolean) {
    try {
      await api.put('/community/profile', { ...profileBody(profile), visible })
      onChange()
    } catch (e) { toast.error(errMsg(e)) }
  }
  async function leave() {
    if (!confirm('¿Borrar tu perfil de comunidad? Se borran también tus propuestas y mensajes.')) return
    try {
      await api.del('/community/profile')
      toast.success('Perfil borrado')
      onChange()
    } catch (e) { toast.error(errMsg(e)) }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <div className="min-w-0 space-y-6">
        <MatchesSection data={matches.data} error={matches.error} reload={matches.reload} onSent={refresh} />
        <IntrosSection data={intros.data} onChange={refresh} onOpen={setChat} />
      </div>
      <div className="space-y-6">
        <Section
          title={profile.alias}
          description={profile.city}
          actions={<Button variant="ghost" size="sm" onClick={() => setEditing(true)}>Editar</Button>}
        >
          <dl className="space-y-2 text-caption">
            <Row k="Ritmo suave" v={<span className="tabular">{profile.pace_label} min/km</span>} />
            <Row k="Objetivo" v={profile.goal_name ? `${profile.goal_name}${profile.goal_date ? `, ${fmtShort(profile.goal_date)}` : ''}` : 'sin carrera'} />
            <Row k="Franjas" v={profile.slots.length ? `${profile.slots.length} de 6` : 'ninguna'} />
            <Row k="Disciplinas" v={profile.disciplines.join(', ') || 'ninguna'} />
          </dl>
          <label className="mt-4 flex items-center justify-between gap-3 border-t pt-4 text-body">
            <span>Visible para otros</span>
            <Switch checked={profile.visible} onCheckedChange={(v) => void toggleVisible(v)} aria-label="Visible para otros" />
          </label>
                    <Button variant="ghost" size="sm" className="mt-3 text-[#ff9592] hover:text-[#ff9592]" onClick={() => void leave()}>Borrar mi perfil</Button>
        </Section>
        <BlocksSection data={blocks.data} onChange={refresh} />
        <SafetyNotes />
      </div>
      <ProfileDialog open={editing} overview={overview} profile={profile} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); onChange() }} />
      <ChatDialog intro={chat} reasons={overview.report_reasons} onClose={() => { setChat(null); refresh() }} />
    </div>
  )
}

function Row({ k, v }: { k: string; v: ReactNode }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-muted-foreground">{k}</dt>
      <dd className="text-right">{v}</dd>
    </div>
  )
}

function profileBody(p: CommunityProfile) {
  return {
    alias: p.alias, city: p.city, slots: p.slots, disciplines: p.disciplines,
    goal_name: p.goal_name, goal_date: p.goal_date, goal_distance_km: p.goal_distance_km, visible: p.visible,
  }
}

// ------------------------------------------------------------------ coincidencias

function MatchesSection({ data, error, reload, onSent }: { data: CommunityMatches | null; error: string | null; reload: () => void; onSent: () => void }) {
  const [target, setTarget] = useState<{ id: number; alias: string } | null>(null)
  const [note, setNote] = useState('')

  async function send() {
    if (!target) return
    try {
      await api.post('/community/intros', { to_profile_id: target.id, note })
      toast.success(`Propuesta enviada a ${target.alias}`)
      setTarget(null)
      setNote('')
      onSent()
    } catch (e) { toast.error(errMsg(e)) }
  }

  if (error) return <ErrorState message={error} onRetry={reload} />
  if (!data) return <PageSkeleton blocks={1} />
  return (
    <Section id="coincidencias" title="Coincidencias" description={data.city}>
      {!data.visible ? (
        <EmptyState title="Tu perfil está oculto" />
      ) : !data.enough ? (
        <EmptyState title={`Aún no hay suficiente gente en ${data.city}`}>
          {data.visible_in_city === 1 ? 'Eres el único perfil visible' : `${data.visible_in_city} perfiles visibles`}. Hacen falta {data.threshold} para ver personas.
        </EmptyState>
      ) : data.matches.length === 0 ? (
        <EmptyState title="Ninguna coincidencia por ahora" />
      ) : (
        <ul className="divide-y">
          {data.matches.map((m) => (
            <li key={m.profile_id} className="flex flex-wrap items-start justify-between gap-3 py-3 first:pt-0 last:pb-0">
              <div className="min-w-0">
                <p className="text-body font-medium">{m.alias} <span className="tabular text-caption font-normal text-muted-foreground">· {m.pace_label} min/km</span></p>
                <ul className="mt-1 space-y-0.5 text-caption text-muted-foreground">
                  {m.reasons.map((r) => <li key={r}>{r}</li>)}
                </ul>
              </div>
              {m.intro_status ? (
                <Badge variant={STATUS[m.intro_status].variant}>{STATUS[m.intro_status].label}</Badge>
              ) : (
                <Button size="sm" variant="secondary" onClick={() => setTarget({ id: m.profile_id, alias: m.alias })}>Proponer</Button>
              )}
            </li>
          ))}
        </ul>
      )}
      <Dialog open={!!target} onOpenChange={(o) => !o && setTarget(null)}>
        {target ? (
          <DialogContent title={`Proponer a ${target.alias}`}>
            <div className="space-y-4">
              <Field label="Nota (opcional)" hint="Sin enlaces ni teléfonos">
                <Textarea value={note} maxLength={280} onChange={(e) => setNote(e.target.value)} placeholder="Suelo salir los sábados temprano por el Retiro." />
              </Field>
              <Button className="w-full" onClick={() => void send()}>Enviar propuesta</Button>
            </div>
          </DialogContent>
        ) : null}
      </Dialog>
    </Section>
  )
}

// ------------------------------------------------------------------ propuestas

function IntrosSection({ data, onChange, onOpen }: { data: CommunityIntros | null; onChange: () => void; onOpen: (i: CommunityIntro) => void }) {
  async function act(i: CommunityIntro, action: 'accept' | 'decline' | 'close') {
    try {
      await api.post(`/community/intros/${i.id}/${action}`)
      onChange()
    } catch (e) { toast.error(errMsg(e)) }
  }
  if (!data) return null
  const list = (title: string, items: CommunityIntro[], received: boolean) => (
    <div>
      <h3 className="mb-2 text-caption font-medium text-muted-foreground">{title}</h3>
      {items.length === 0 ? <p className="text-caption text-subtle">Ninguna.</p> : (
        <ul className="divide-y">
          {items.map((i) => (
            <li key={i.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
              <div className="min-w-0">
                <p className="text-body">{i.other?.alias ?? 'perfil borrado'} <Badge variant={STATUS[i.status].variant} className="ml-1">{STATUS[i.status].label}</Badge></p>
                {i.note ? <p className="mt-0.5 text-caption text-muted-foreground">{i.note}</p> : null}
              </div>
              <div className="flex gap-1">
                {received && i.status === 'pending' ? (
                  <>
                    <Button size="sm" onClick={() => void act(i, 'accept')}>Aceptar</Button>
                    <Button size="sm" variant="ghost" onClick={() => void act(i, 'decline')}>Rechazar</Button>
                  </>
                ) : null}
                {i.status === 'accepted' || i.status === 'closed' ? (
                  <Button size="sm" variant="secondary" onClick={() => onOpen(i)}><MessageSquare />Mensajes</Button>
                ) : null}
                {i.status === 'accepted' ? <Button size="sm" variant="ghost" onClick={() => void act(i, 'close')}>Cerrar</Button> : null}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
  return (
    <Section id="propuestas" title="Propuestas">
      <div className="space-y-5">
        {list('Recibidas', data.received, true)}
        {list('Enviadas', data.sent, false)}
      </div>
    </Section>
  )
}

// ------------------------------------------------------------------ conversación

function ChatDialog({ intro, reasons, onClose }: { intro: CommunityIntro | null; reasons: string[]; onClose: () => void }) {
  const { data, reload } = useApi<CommunityMessage[]>(intro ? `/community/intros/${intro.id}/messages` : null)
  const [text, setText] = useState('')
  const [reporting, setReporting] = useState(false)
  const [reason, setReason] = useState(reasons[0] ?? '')
  const [details, setDetails] = useState('')
  const other = intro?.other

  async function send() {
    if (!intro || !text.trim()) return
    try {
      await api.post(`/community/intros/${intro.id}/messages`, { text })
      setText('')
      void reload()
    } catch (e) { toast.error(errMsg(e)) }
  }
  async function blockOther() {
    if (!other || !confirm(`¿Bloquear a ${other.alias}? Se cierra la conversación y no volveréis a coincidir.`)) return
    try {
      await api.post('/community/blocks', { profile_id: other.profile_id })
      toast.success(`${other.alias} bloqueado`)
      onClose()
    } catch (e) { toast.error(errMsg(e)) }
  }
  async function sendReport() {
    if (!other) return
    try {
      await api.post('/community/reports', { profile_id: other.profile_id, reason, details })
      toast.success('Denuncia enviada')
      setReporting(false)
      setDetails('')
    } catch (e) { toast.error(errMsg(e)) }
  }

  return (
    <Dialog open={!!intro} onOpenChange={(o) => { if (!o) { setReporting(false); onClose() } }}>
      {intro ? (
        <DialogContent title={other ? `Con ${other.alias}` : 'Conversación'}>
          {reporting ? (
            <div className="space-y-4">
              <Field label="Motivo">
                <Select value={reason} onChange={(e) => setReason(e.target.value)}>
                  {reasons.map((r) => <option key={r} value={r}>{r}</option>)}
                </Select>
              </Field>
              <Field label="Detalles (opcional)"><Textarea value={details} maxLength={1000} onChange={(e) => setDetails(e.target.value)} /></Field>
              <div className="flex gap-2">
                <Button className="flex-1" onClick={() => void sendReport()}>Enviar denuncia</Button>
                <Button variant="ghost" onClick={() => setReporting(false)}>Volver</Button>
              </div>
            </div>
          ) : (
            <div className="space-y-4">
              <div className="max-h-[50dvh] space-y-2 overflow-y-auto" aria-live="polite">
                {!data ? <p className="text-caption text-subtle">Cargando…</p> : data.length === 0 ? (
                  <p className="text-caption text-muted-foreground">Todavía no hay mensajes.</p>
                ) : data.map((m) => (
                  <div key={m.id} className={cn('max-w-[85%] rounded-lg px-3 py-2 text-body', m.mine ? 'ml-auto bg-muted' : 'border')}>
                    <span className="sr-only">{m.mine ? 'Tú: ' : `${other?.alias ?? 'Otra persona'}: `}</span>
                    {m.text}
                  </div>
                ))}
              </div>
              {intro.status === 'accepted' ? (
                <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); void send() }}>
                  <Input aria-label="Mensaje" value={text} maxLength={1000} onChange={(e) => setText(e.target.value)} placeholder="Escribe un mensaje" />
                  <Button type="submit" disabled={!text.trim()}>Enviar</Button>
                </form>
              ) : <p className="text-caption text-muted-foreground">Conversación cerrada.</p>}
              {other ? (
                <div className="flex gap-1 border-t pt-3">
                  <Button size="sm" variant="ghost" onClick={() => void blockOther()}><Ban />Bloquear</Button>
                  <Button size="sm" variant="ghost" onClick={() => setReporting(true)}><Flag />Denunciar</Button>
                </div>
              ) : null}
            </div>
          )}
        </DialogContent>
      ) : null}
    </Dialog>
  )
}

// ------------------------------------------------------------------ bloqueos y seguridad

function BlocksSection({ data, onChange }: { data: CommunityBlock[] | null; onChange: () => void }) {
  async function unblock(b: CommunityBlock) {
    try {
      await api.del(`/community/blocks/${b.profile_id}`)
      onChange()
    } catch (e) { toast.error(errMsg(e)) }
  }
  if (!data || data.length === 0) return null
  return (
    <Section title="Bloqueados">
      <ul className="divide-y">
        {data.map((b) => (
          <li key={b.profile_id} className="flex items-center justify-between py-2 text-body">
            {b.alias}
            <Button size="sm" variant="ghost" onClick={() => void unblock(b)}>Quitar bloqueo</Button>
          </li>
        ))}
      </ul>
    </Section>
  )
}

function SafetyNotes() {
  return (
    <Section title={<span className="flex items-center gap-2"><ShieldCheck className="size-4" strokeWidth={1.75} aria-hidden />Seguridad</span>}>
      <ul className="space-y-2 text-caption text-muted-foreground">
        <li>La primera vez, en un sitio público.</li>
        <li>Dile a alguien con quién vas.</li>
        <li>Bloquear es inmediato y silencioso.</li>
      </ul>
    </Section>
  )
}

// ------------------------------------------------------------------ formulario

function ProfileDialog({ open, overview, profile, onClose, onSaved }: {
  open: boolean
  overview: CommunityOverview
  profile: CommunityProfile | null
  onClose: () => void
  onSaved: () => void
}) {
  const g = overview.defaults.goal
  const [form, setForm] = useState(() => profile ? profileBody(profile) : {
    alias: '', city: overview.cities.includes('Madrid') ? 'Madrid' : (overview.cities[0] ?? ''), slots: [] as string[], disciplines: ['carrera'],
    goal_name: g?.name ?? null, goal_date: g?.date ?? null, goal_distance_km: g?.distance_km ?? null, visible: true,
  })
  const [busy, setBusy] = useState(false)
  const toggle = (key: 'slots' | 'disciplines', v: string) =>
    setForm((f) => ({ ...f, [key]: f[key].includes(v) ? f[key].filter((x) => x !== v) : [...f[key], v] }))

  async function save() {
    setBusy(true)
    try {
      await api.put('/community/profile', form)
      toast.success('Perfil guardado')
      onSaved()
    } catch (e) { toast.error(errMsg(e)) } finally { setBusy(false) }
  }

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      {open ? (
        <DialogContent title={profile ? 'Editar perfil de comunidad' : 'Tu perfil de comunidad'}>
          <div className="space-y-4">
            <Field label="Alias" hint="3 a 24 caracteres, sin tu nombre">
              <Input value={form.alias} maxLength={24} onChange={(e) => setForm({ ...form, alias: e.target.value })} autoComplete="off" />
            </Field>
            <Field label="Ciudad">
              <Select value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })}>
                {overview.cities.map((c) => <option key={c} value={c}>{c}</option>)}
              </Select>
            </Field>
            <fieldset>
              <legend className="mb-1.5 text-caption text-muted-foreground">Cuándo puedes entrenar</legend>
              <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                {overview.slots.map((s) => (
                  <label key={s.id} className="flex items-center gap-2 text-body">
                    <input type="checkbox" className="size-4 accent-[var(--color-accent)]" checked={form.slots.includes(s.id)} onChange={() => toggle('slots', s.id)} />
                    {s.label}
                  </label>
                ))}
              </div>
            </fieldset>
            <fieldset>
              <legend className="mb-1.5 text-caption text-muted-foreground">Disciplinas</legend>
              <div className="flex flex-wrap gap-x-4 gap-y-1.5">
                {overview.disciplines.map((d) => (
                  <label key={d} className="flex items-center gap-2 text-body">
                    <input type="checkbox" className="size-4 accent-[var(--color-accent)]" checked={form.disciplines.includes(d)} onChange={() => toggle('disciplines', d)} />
                    {d}
                  </label>
                ))}
              </div>
            </fieldset>
            <div className="grid grid-cols-[minmax(0,1fr)_9rem] gap-3">
              <Field label="Carrera objetivo"><Input value={form.goal_name ?? ''} maxLength={80} onChange={(e) => setForm({ ...form, goal_name: e.target.value || null })} /></Field>
              <Field label="Fecha"><Input type="date" value={form.goal_date ?? ''} onChange={(e) => setForm({ ...form, goal_date: e.target.value || null })} /></Field>
            </div>
            <p className="text-caption text-muted-foreground">
              Ritmo suave: <span className="tabular text-foreground">{profile?.pace_label ?? overview.defaults.pace_label} min/km</span>
            </p>
            <Button className="w-full" onClick={() => void save()} disabled={busy || form.alias.trim().length < 3}>Guardar</Button>
          </div>
        </DialogContent>
      ) : null}
    </Dialog>
  )
}
