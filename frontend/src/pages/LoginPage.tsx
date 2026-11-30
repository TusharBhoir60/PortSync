import { useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { ApiError } from '../api/client'
import { useAuth } from '../auth/AuthContext'

interface LoginLocationState {
  from?: { pathname?: string; search?: string; hash?: string }
}

function returnPath(state: unknown): string {
  const from = (state as LoginLocationState | null)?.from
  if (!from?.pathname || !from.pathname.startsWith('/') || from.pathname.startsWith('//') || from.pathname === '/login') return '/'
  return `${from.pathname}${from.search ?? ''}${from.hash ?? ''}`
}

function loginError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'The email or password is incorrect. Accounts must be active to sign in; new registrations require administrator approval.'
    if (error.status === 0) return 'PortSync could not be reached. Check your connection and try again.'
    return error.message || 'Sign in could not be completed.'
  }
  return 'Sign in could not be completed. Try again.'
}

export function LoginPage() {
  const { status, login } = useAuth()
  const location = useLocation()
  const destination = returnPath(location.state)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  if (status === 'authenticated') return <Navigate to={destination} replace />

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting) return
    setSubmitting(true)
    setError(null)
    try {
      await login({ email: email.trim(), password })
    } catch (reason) {
      setError(loginError(reason))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="grid min-h-screen place-items-center bg-port-bg px-5 py-10 text-port-primary">
      <section className="w-full min-w-0 max-w-md rounded-lg border border-port-border bg-port-panel p-5 shadow-xl shadow-black/20 sm:p-9" aria-labelledby="login-heading">
        <div className="mb-8 flex items-center gap-3">
          <span className="grid size-10 place-items-center rounded-md bg-port-teal text-lg font-bold text-port-bg" aria-hidden="true">P</span>
          <div>
            <p className="text-lg font-semibold tracking-wide text-white">PortSync</p>
            <p className="text-xs text-port-text-secondary">Port resource platform</p>
          </div>
        </div>
        <p className="text-xs font-semibold uppercase tracking-[0.2em] text-port-cyan">Secure access</p>
        <h1 id="login-heading" className="mt-2 text-2xl font-semibold tracking-tight text-white">Sign in to PortSync</h1>
        <p className="mt-2 text-sm text-port-text-secondary">Use your PortSync account to continue.</p>

        <form className="mt-8 space-y-5" onSubmit={handleSubmit}>
          <div>
            <label htmlFor="email" className="mb-2 block text-sm font-medium text-port-primary">Email</label>
            <input
              id="email"
              name="email"
              type="email"
              autoComplete="username"
              required
              maxLength={320}
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              disabled={submitting}
              className="w-full rounded-md border border-port-border bg-port-bg px-4 py-3 text-port-primary outline-none placeholder:text-port-muted focus:border-port-cyan focus:ring-2 focus:ring-port-cyan/20 disabled:opacity-60"
            />
          </div>
          <div>
            <label htmlFor="password" className="mb-2 block text-sm font-medium text-port-primary">Password</label>
            <div className="relative">
              <input
                id="password"
                name="password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="current-password"
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                disabled={submitting}
                className="w-full rounded-md border border-port-border bg-port-bg px-4 py-3 pr-20 text-port-primary outline-none placeholder:text-port-muted focus:border-port-cyan focus:ring-2 focus:ring-port-cyan/20 disabled:opacity-60"
              />
              <button
                type="button"
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                aria-pressed={showPassword}
                onClick={() => setShowPassword((shown) => !shown)}
                className="absolute inset-y-0 right-2 my-1 rounded-md px-3 text-sm font-medium text-port-teal hover:bg-port-elevated focus:outline-2 focus:outline-port-cyan"
              >
                {showPassword ? 'Hide' : 'Show'}
              </button>
            </div>
          </div>
          {error && <p role="alert" className="break-words rounded-lg border border-rose-400/30 bg-rose-400/10 px-3 py-2 text-sm text-rose-200">{error}</p>}
          <button
            type="submit"
            disabled={submitting}
            className="flex w-full items-center justify-center rounded-md bg-port-teal px-4 py-3 font-semibold text-port-bg transition-colors hover:bg-port-teal/90 focus:outline-2 focus:outline-offset-2 focus:outline-port-cyan disabled:cursor-wait disabled:opacity-60"
          >
            {submitting ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
        <p className="mt-6 text-center text-sm text-port-text-secondary">Need PortSync access? <Link to="/register" className="font-medium text-port-teal underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-port-cyan">Request an account</Link></p>
        <p className="mt-6 text-center text-xs text-port-muted">Access is managed by your PortSync administrator.</p>
      </section>
    </main>
  )
}
