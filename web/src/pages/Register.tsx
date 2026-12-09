import { useEffect, useState, type FormEvent } from 'react'
import { api } from '@/lib/api'
import { BRAND } from '@/brand'
import { Button } from '@/components/ui/button'
import { Field, Input } from '@/components/ui/input'
import { GridGlow } from '@/components/art/GridGlow'
import { Mark } from '@/components/art/Logo'

const USERNAME = /^[a-z0-9][a-z0-9._-]{2,23}$/

/** Alta con una invitación (/invitacion/:token). Cada cuenta solo ve sus propios datos. */
export default function RegisterPage({ token }: { token: string }) {
  const [valid, setValid] = useState<boolean | null>(null)
  const [name, setName] = useState('')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [repeat, setRepeat] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api.get<{ valid: boolean }>(`/auth/invite/${encodeURIComponent(token)}`).then((r) => setValid(r.valid)).catch(() => setValid(false))
  }, [token])

  const user = username.trim().toLowerCase()
  const problem =
    user && !USERNAME.test(user) ? 'Usuario: 3-24 letras sin espacios (a-z, 0-9, . _ -)'
    : password && password.length < 8 ? 'La contraseña necesita al menos 8 caracteres'
    : repeat && repeat !== password ? 'Las contraseñas no coinciden'
    : null

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (problem) return
    setBusy(true)
    setError(null)
    try {
      await api.post('/auth/register', { token, username: user, password, name: name.trim() })
      localStorage.removeItem('onboarding.skipped')
      window.location.href = '/'
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Error')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="relative flex min-h-dvh items-center justify-center overflow-hidden px-6 py-10">
      <GridGlow width={1200} height={900} cell={32} className="absolute inset-0 -z-10 h-full w-full text-border" />
      <form onSubmit={submit} className="w-full max-w-xs space-y-8" aria-label="Crear cuenta">
        <div className="space-y-4">
          <Mark className="size-10" />
          <div>
            <h1 className="text-display font-semibold lowercase tracking-[-0.045em]">{BRAND.name}</h1>
            <p className="mt-1 text-body text-muted-foreground">
              {valid === false ? 'Esta invitación ya se usó o ha caducado. Pide otra.' : 'Crea tu cuenta. Tus datos solo los ves tú.'}
            </p>
          </div>
        </div>
        {valid ? (
          <div className="space-y-3">
            <Field label="Nombre"><Input autoFocus autoComplete="given-name" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} /></Field>
            <Field label="Usuario"><Input autoComplete="username" autoCapitalize="none" autoCorrect="off" spellCheck={false} value={username} maxLength={24} onChange={(e) => setUsername(e.target.value)} /></Field>
            <Field label="Contraseña"><Input type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
            <Field label="Repite la contraseña"><Input type="password" autoComplete="new-password" value={repeat} onChange={(e) => setRepeat(e.target.value)} /></Field>
            {problem || error ? <p role="alert" className="text-caption text-bad">{problem ?? error}</p> : null}
            <Button className="w-full" disabled={busy || !!problem || !user || !password || repeat !== password}>
              {busy ? 'Creando…' : 'Crear cuenta'}
            </Button>
          </div>
        ) : null}
        {valid === false ? <a href="/" className="block text-center text-body text-muted-foreground underline underline-offset-4">Ir a entrar</a> : null}
      </form>
    </main>
  )
}
