import { useState, type FormEvent } from 'react'
import { api } from '@/lib/api'
import { BRAND } from '@/brand'
import { Button } from '@/components/ui/button'
import { Field, Input } from '@/components/ui/input'
import { GridGlow } from '@/components/art/GridGlow'
import { Mark } from '@/components/art/Logo'

export default function LoginPage({ onLogin }: { onLogin: () => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await api.post('/auth/login', { username: username.trim(), password })
      onLogin()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Error')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="relative flex min-h-dvh items-center justify-center overflow-hidden px-6">
      <GridGlow width={1200} height={900} cell={32} className="absolute inset-0 -z-10 h-full w-full text-border" />
      <form onSubmit={submit} className="w-full max-w-xs space-y-8" aria-label="Entrar">
        <div className="space-y-4">
          <Mark className="size-10" />
          <div>
            <h1 className="text-display font-semibold lowercase tracking-[-0.045em]">{BRAND.name}</h1>
            <p className="mt-1 text-body text-muted-foreground">{BRAND.tagline} {BRAND.description}</p>
          </div>
        </div>
        <div className="space-y-3">
          <Field label="Usuario">
            <Input autoFocus autoComplete="username" autoCapitalize="none" autoCorrect="off" spellCheck={false} value={username} onChange={(e) => setUsername(e.target.value)} aria-invalid={error ? true : undefined} />
          </Field>
          <Field label="Contraseña">
            <Input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} aria-invalid={error ? true : undefined} aria-describedby={error ? 'login-error' : undefined} />
          </Field>
          {error ? <p id="login-error" role="alert" className="text-caption text-bad">{error}</p> : null}
          <Button className="w-full" disabled={busy || !password || !username.trim()}>{busy ? 'Entrando…' : 'Entrar'}</Button>
        </div>
      </form>
    </main>
  )
}
