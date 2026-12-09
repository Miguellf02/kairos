import { BRAND } from '@/brand'
import { useState, type ReactNode } from 'react'
import { Link, NavLink, useLocation } from 'react-router-dom'
import { CalendarRange, Crosshair, Home, LineChart, LogOut, MoreHorizontal, Plus, Settings, Target, Telescope, Users, Utensils, type LucideIcon } from 'lucide-react'
import { Dialog, DialogContent } from '@/components/ui/dialog'
import { QuickAdd } from '@/components/QuickAdd'
import * as DialogPrimitive from '@radix-ui/react-dialog'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { AiStatusDot } from '@/components/AiStatus'
import { Logo } from '@/components/art/Logo'

type NavItem = { to: string; label: string; icon: LucideIcon; end?: boolean }

// Barra inferior como en las apps de entreno: dos pestañas, «+» en el centro, dos pestañas.
const PRIMARY: NavItem[] = [
  { to: '/', label: 'Hoy', icon: Home, end: true },
  { to: '/plan', label: 'Plan', icon: CalendarRange },
  { to: '/progreso', label: 'Progreso', icon: LineChart },
]
const SECONDARY: NavItem[] = [
  { to: '/nutricion', label: 'Nutrición', icon: Utensils },
  { to: '/foco', label: 'Foco', icon: Crosshair },
  { to: '/objetivos', label: 'Objetivos', icon: Target },
  { to: '/futuro', label: 'Futuro', icon: Telescope },
  { to: '/comunidad', label: 'Comunidad', icon: Users },
  { to: '/ajustes', label: 'Ajustes', icon: Settings },
]

async function logout() {
  await api.post('/auth/logout')
  localStorage.removeItem('onboarding.skipped')
  window.location.href = '/'
}

export function Shell({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-dvh md:grid md:grid-cols-[14rem_minmax(0,1fr)]">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-card focus:px-3 focus:py-2">
        Saltar al contenido
      </a>
      <SideNav />
      <MobileTopBar />
      <main id="main" className="mx-auto w-full max-w-5xl px-4 pb-28 pt-6 sm:px-6 md:px-10 md:pb-16 md:pt-10">{children}</main>
      <BottomNav />
    </div>
  )
}

function SideNav() {
  return (
    <aside className="vt-side sticky top-0 hidden h-dvh flex-col border-r px-3 py-5 md:flex">
      <Link to="/" className="mb-6 px-2" aria-label={`${BRAND.name}: ir a Hoy`}><Logo /></Link>
      <AddButton className="mb-5 flex h-10 items-center justify-center gap-2 rounded-lg bg-accent text-body font-medium text-accent-foreground transition-transform active:scale-[0.98]">
        <Plus className="size-4" strokeWidth={2.5} aria-hidden />Registrar
      </AddButton>
      <nav aria-label="Principal" className="flex flex-col gap-0.5">
        {PRIMARY.map((n) => <SideLink key={n.to} item={n} />)}
        <div className="my-3 border-t" role="separator" />
        {SECONDARY.map((n) => <SideLink key={n.to} item={n} />)}
      </nav>
      <div className="mt-auto flex items-center justify-between px-2">
        <AiStatusDot />
        <button type="button" onClick={logout} className="flex items-center gap-1.5 rounded-md px-2 py-1 text-caption text-muted-foreground transition-colors hover:bg-muted hover:text-foreground">
          <LogOut className="size-3.5" aria-hidden />Salir
        </button>
      </div>
    </aside>
  )
}

function SideLink({ item }: { item: NavItem }) {
  return (
    <NavLink
      to={item.to}
      end={item.end}
      className={({ isActive }) => cn(
        'flex items-center gap-2.5 rounded-md px-2 py-1.5 text-body transition-colors',
        isActive ? 'bg-muted text-foreground' : 'text-muted-foreground hover:bg-muted/60 hover:text-foreground',
      )}
    >
      {({ isActive }) => (
        <>
          <item.icon className={cn('size-4', isActive && 'text-accent')} strokeWidth={1.75} aria-hidden />
          {item.label}
        </>
      )}
    </NavLink>
  )
}

function MobileTopBar() {
  return (
    // Fondo opaco y un margen bajo la barra de estado: el borde superior de iOS difumina lo que
    // queda debajo, y con fondo translúcido el logo salía borroso.
    <header className="vt-top pt-safe-top sticky top-0 z-40 border-b bg-background md:hidden">
      <div className="flex h-12 items-center justify-between px-4">
        <Link to="/" aria-label={`${BRAND.name}: ir a Hoy`}><Logo /></Link>
        <AiStatusDot />
      </div>
    </header>
  )
}

function BottomNav() {
  const [more, setMore] = useState(false)
  const { pathname } = useLocation()
  const inMore = SECONDARY.some((n) => pathname.startsWith(n.to))
  return (
    <nav aria-label="Principal" className="vt-bottom pb-safe fixed inset-x-0 bottom-0 z-40 border-t bg-background/90 backdrop-blur-xl md:hidden">
      <div className="mx-auto grid h-16 max-w-md grid-cols-5">
        {PRIMARY.slice(0, 2).map((n) => <TabLink key={n.to} n={n} />)}
        <div className="flex items-center justify-center">
          <AddButton className="flex size-12 items-center justify-center rounded-full bg-accent text-accent-foreground transition-transform active:scale-90" label="Registrar">
            <Plus className="size-6" strokeWidth={2.5} aria-hidden />
          </AddButton>
        </div>
        {PRIMARY.slice(2).map((n) => <TabLink key={n.to} n={n} />)}
        <DialogPrimitive.Root open={more} onOpenChange={setMore}>
          <DialogPrimitive.Trigger className={cn('flex flex-col items-center justify-center gap-1 text-caption', inMore ? 'text-foreground' : 'text-subtle')}>
            <MoreHorizontal className={cn('size-5', inMore && 'text-accent')} strokeWidth={1.75} aria-hidden />
            Más
          </DialogPrimitive.Trigger>
          <DialogPrimitive.Portal>
            <DialogPrimitive.Overlay className="dialog-overlay fixed inset-0 z-50 bg-black/60" />
            <DialogPrimitive.Content className="sheet pb-safe fixed inset-x-0 bottom-0 z-50 rounded-t-xl border-t bg-card px-3 pt-3 focus:outline-none">
              <DialogPrimitive.Title className="sr-only">Más secciones</DialogPrimitive.Title>
              <DialogPrimitive.Description className="sr-only">Objetivos, futuro, ajustes y salir</DialogPrimitive.Description>
              <div className="mx-auto mb-3 h-1 w-10 rounded-full bg-input" aria-hidden />
              <ul className="pb-4">
                {SECONDARY.map((n) => (
                  <li key={n.to}>
                    <NavLink to={n.to} onClick={() => setMore(false)} className={({ isActive }) => cn('flex items-center gap-3 rounded-md px-3 py-3 text-lead', isActive ? 'bg-muted' : 'hover:bg-muted/60')}>
                      <n.icon className="size-5 text-muted-foreground" strokeWidth={1.75} aria-hidden />{n.label}
                    </NavLink>
                  </li>
                ))}
                <li>
                  <button type="button" onClick={logout} className="flex w-full items-center gap-3 rounded-md px-3 py-3 text-lead text-muted-foreground hover:bg-muted/60">
                    <LogOut className="size-5" strokeWidth={1.75} aria-hidden />Salir
                  </button>
                </li>
              </ul>
            </DialogPrimitive.Content>
          </DialogPrimitive.Portal>
        </DialogPrimitive.Root>
      </div>
    </nav>
  )
}

function TabLink({ n }: { n: NavItem }) {
  return (
    <NavLink
      to={n.to}
      end={n.end}
      className={({ isActive }) => cn('flex flex-col items-center justify-center gap-1 text-caption transition-colors', isActive ? 'text-foreground' : 'text-subtle')}
    >
      {({ isActive }) => (
        <>
          <n.icon className={cn('size-5', isActive && 'text-accent')} strokeWidth={1.75} aria-hidden />
          {n.label}
        </>
      )}
    </NavLink>
  )
}

/** Botón «+»: abre la hoja de registro rápido (comida, peso, entreno). */
function AddButton({ className, children, label }: { className: string; children: ReactNode; label?: string }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button type="button" className={className} onClick={() => setOpen(true)} aria-label={label}>{children}</button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent title="Registrar">
          <QuickAdd onDone={() => setOpen(false)} />
        </DialogContent>
      </Dialog>
    </>
  )
}
