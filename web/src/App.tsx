import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState, ViewTransition } from 'react'
import { Navigate, Route, Routes, useLocation, useParams } from 'react-router-dom'
import { Toaster } from 'sonner'
import { api, UNAUTHORIZED_EVENT } from '@/lib/api'
import type { Me, Onboarding } from '@/lib/types'
import { MeContext } from '@/lib/me'
import { Shell } from '@/components/Shell'
import { PageSkeleton } from '@/components/ui/page'
import LoginPage from '@/pages/Login'
import TodayPage from '@/pages/Today'

// Las páginas secundarias se cargan bajo demanda: el primer pintado (Hoy) es más rápido.
const PlanPage = lazy(() => import('@/pages/Plan'))
const NutritionPage = lazy(() => import('@/pages/Nutrition'))
const ProgressPage = lazy(() => import('@/pages/Progress'))
const GoalsPage = lazy(() => import('@/pages/Goals'))
const FuturePage = lazy(() => import('@/pages/Future'))
const SettingsPage = lazy(() => import('@/pages/Settings'))
const CommunityPage = lazy(() => import('@/pages/Community'))
const FocusPage = lazy(() => import('@/pages/Focus'))
const FocusMarkPage = lazy(() => import('@/pages/Focus').then((m) => ({ default: m.FocusMarkPage })))
const OnboardingPage = lazy(() => import('@/pages/Onboarding'))
const RegisterPage = lazy(() => import('@/pages/Register'))

const ONBOARDING_SKIPPED = 'onboarding.skipped'

type Auth = 'loading' | 'out' | 'in'

export default function App() {
  const [auth, setAuth] = useState<Auth>('loading')
  const [onboarding, setOnboarding] = useState<boolean | null>(null)
  const [me, setMe] = useState<Me | null>(null)
  const invite = window.location.pathname.match(/^\/invitacion\/([^/]+)$/)?.[1]

  useEffect(() => {
    if (auth === 'loading') return
    api.get<{ authenticated: boolean; user: Me | null }>('/auth/me').then((r) => setMe(r.user)).catch(() => setMe(null))
  }, [auth])

  useEffect(() => {
    api.get<{ authenticated: boolean }>('/auth/me').then((r) => setAuth(r.authenticated ? 'in' : 'out')).catch(() => setAuth('out'))
    const onUnauth = () => setAuth('out')
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauth)
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauth)
  }, [])

  useEffect(() => {
    if (auth !== 'in') return
    if (localStorage.getItem(ONBOARDING_SKIPPED)) { setOnboarding(false); return }
    api.get<Onboarding>('/onboarding').then((o) => setOnboarding(o.needed)).catch(() => setOnboarding(false))
  }, [auth])

  const toaster = (
    <Toaster theme="dark" position="top-center" toastOptions={{ className: '!bg-card !border-border !text-foreground' }} />
  )

  if (invite) {
    return (<>{toaster}<Suspense fallback={<div className="min-h-dvh bg-background" />}><RegisterPage token={decodeURIComponent(invite)} /></Suspense></>)
  }
  if (auth === 'loading' || (auth === 'in' && onboarding === null)) return <div className="min-h-dvh bg-background" />
  if (auth === 'out') return (<>{toaster}<LoginPage onLogin={() => setAuth('in')} /></>)
  if (onboarding) {
    const finish = (skipped: boolean) => {
      if (skipped) localStorage.setItem(ONBOARDING_SKIPPED, '1')
      setOnboarding(false)
    }
    return (
      <>
        {toaster}
        <Suspense fallback={<div className="min-h-dvh bg-background" />}><OnboardingPage onDone={finish} /></Suspense>
      </>
    )
  }

  return (
    <MeContext value={me}>
      {toaster}
      <Shell>
        <ScrollToTop />
        {/* Cambio de pantalla animado (index.css, «movimiento»). React Router navega dentro de
            startTransition, así que React lanza la View Transition sola. */}
        <ViewTransition default={{ "day-next": "day-next", "day-prev": "day-prev", default: "page" }}>
        <Suspense fallback={<PageSkeleton />}>
          <Routes>
            <Route path="/" element={<TodayPage />} />
            <Route path="/dia/:date" element={<TodayPage />} />
            <Route path="/check/:date" element={<LegacyDay />} />
            <Route path="/plan" element={<PlanPage />} />
            <Route path="/nutricion" element={<NutritionPage />} />
            <Route path="/progreso" element={<ProgressPage />} />
            <Route path="/objetivos" element={<GoalsPage />} />
            <Route path="/foco" element={<FocusPage />} />
            <Route path="/foco/marcar/:id/:outcome" element={<FocusMarkPage />} />
            <Route path="/futuro" element={<FuturePage />} />
            <Route path="/ajustes" element={<SettingsPage />} />
            <Route path="/comunidad" element={<CommunityPage />} />
            {/* Rutas de la v1: enlaces de emails antiguos y marcadores */}
            <Route path="/log" element={<Navigate to="/nutricion" replace />} />
            <Route path="/log/comida" element={<Navigate to="/nutricion" replace />} />
            <Route path="/log/peso" element={<Navigate to="/progreso" replace />} />
            <Route path="/log/entreno" element={<Navigate to="/progreso#entrenos" replace />} />
            <Route path="/stats" element={<Navigate to="/progreso" replace />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Suspense>
        </ViewTransition>
      </Shell>
    </MeContext>
  )
}

/** Cada pantalla nueva empieza arriba; los anclajes (#peso) sí bajan a su sitio. */
function ScrollToTop() {
  const { pathname, hash } = useLocation()
  const prev = useRef(pathname)
  useLayoutEffect(() => {
    // Entre días de Hoy (/ y /dia/...) no se mueve el scroll: se pasa de página donde estabas.
    const isDay = (p: string) => p === '/' || p.startsWith('/dia/')
    const betweenDays = isDay(prev.current) && isDay(pathname)
    prev.current = pathname
    if (hash) document.getElementById(hash.slice(1))?.scrollIntoView({ block: 'start' })
    else if (!betweenDays) window.scrollTo(0, 0)
  }, [pathname, hash])
  return null
}

function LegacyDay() {
  const { date } = useParams()
  return <Navigate to={date ? `/dia/${date}` : '/'} replace />
}
