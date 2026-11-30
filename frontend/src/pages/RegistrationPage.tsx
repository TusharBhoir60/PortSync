import { useState, type FormEvent, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, getValidationIssues } from '../api/client'
import { registerAccount } from '../api/services/accounts'

export function RegistrationPage() {
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [pendingMessage, setPendingMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting) return
    const nextErrors: Record<string, string> = {}
    if (!name.trim()) nextErrors.name = 'Enter your full name.'
    else if (name.trim().length > 200) nextErrors.name = 'Name must be 200 characters or fewer.'
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email.trim()) || email.trim().length > 320) nextErrors.email = 'Enter a valid email address.'
    if (password.length < 12 || password.length > 128) nextErrors.password = 'Password must be 12–128 characters.'
    if (password !== confirmation) nextErrors.password_confirmation = 'Passwords do not match.'
    setFieldErrors(nextErrors)
    setError(null)
    if (Object.keys(nextErrors).length) return

    setSubmitting(true)
    try {
      const result = await registerAccount({
        name: name.trim(),
        email: email.trim(),
        password,
        password_confirmation: confirmation,
      })
      setPendingMessage(result.message)
      setPassword('')
      setConfirmation('')
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 422) {
        const issues = getValidationIssues(reason)
        const mapped: Record<string, string> = {}
        for (const issue of issues) {
          const field = issue.path.at(-1)
          if (typeof field === 'string' && ['name', 'email', 'password', 'password_confirmation'].includes(field)) {
            mapped[field] = field === 'password_confirmation' && issue.message.includes('match')
              ? 'Passwords do not match.'
              : `Please check this ${field.replaceAll('_', ' ')}.`
          }
        }
        setFieldErrors(mapped)
        setError(Object.keys(mapped).length ? null : reason.message)
      } else {
        setError(reason instanceof ApiError
          ? reason.status === 0
            ? 'PortSync could not be reached. Check your connection and try again.'
            : reason.message
          : 'Registration could not be completed. Try again.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="grid min-h-screen place-items-center bg-port-bg px-5 py-10 text-port-primary">
      <section className="w-full min-w-0 max-w-lg rounded-lg border border-port-border bg-port-panel p-5 shadow-xl shadow-black/20 sm:p-9" aria-labelledby="registration-heading">
        <div className="mb-8 flex items-center gap-3">
          <span className="grid size-10 place-items-center rounded-md bg-port-teal text-lg font-bold text-port-bg" aria-hidden="true">P</span>
          <div><p className="text-lg font-semibold tracking-wide text-white">PortSync</p><p className="text-xs text-port-text-secondary">Port resource platform</p></div>
        </div>
        {pendingMessage ? (
          <div role="status" aria-live="polite">
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-port-cyan">Registration received</p>
            <h1 id="registration-heading" className="mt-2 text-2xl font-semibold text-white">Pending administrator approval</h1>
            <p className="mt-4 text-sm text-port-text-secondary">{pendingMessage}</p>
            <p className="mt-2 text-sm text-port-text-secondary">You are not signed in. You can sign in after an administrator activates your account.</p>
            <Link to="/login" className="mt-7 inline-flex min-h-11 items-center justify-center rounded-md bg-port-teal px-4 py-2 font-semibold text-port-bg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan">Return to sign in</Link>
          </div>
        ) : (
          <>
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-port-cyan">Request access</p>
            <h1 id="registration-heading" className="mt-2 text-2xl font-semibold tracking-tight text-white">Create an account</h1>
            <p className="mt-2 text-sm text-port-text-secondary">New accounts require administrator approval before sign in.</p>
            <form className="mt-7 space-y-4" onSubmit={handleSubmit} noValidate>
              <Field label="Full name" id="registration-name" error={fieldErrors.name}>
                <input id="registration-name" name="name" autoComplete="name" required maxLength={200} value={name} onChange={(event) => setName(event.target.value)} disabled={submitting} aria-invalid={Boolean(fieldErrors.name)} aria-describedby={fieldErrors.name ? 'registration-name-error' : undefined} className={inputClass} />
              </Field>
              <Field label="Email" id="registration-email" error={fieldErrors.email}>
                <input id="registration-email" name="email" type="email" autoComplete="email" required maxLength={320} value={email} onChange={(event) => setEmail(event.target.value)} disabled={submitting} aria-invalid={Boolean(fieldErrors.email)} aria-describedby={fieldErrors.email ? 'registration-email-error' : undefined} className={inputClass} />
              </Field>
              <Field label="Password" id="registration-password" error={fieldErrors.password} hint="Use 12 to 128 characters.">
                <input id="registration-password" name="password" type="password" autoComplete="new-password" required minLength={12} maxLength={128} value={password} onChange={(event) => setPassword(event.target.value)} disabled={submitting} aria-invalid={Boolean(fieldErrors.password)} aria-describedby={fieldErrors.password ? 'registration-password-error' : 'registration-password-hint'} className={inputClass} />
              </Field>
              <Field label="Confirm password" id="registration-confirmation" error={fieldErrors.password_confirmation}>
                <input id="registration-confirmation" name="password_confirmation" type="password" autoComplete="new-password" required minLength={12} maxLength={128} value={confirmation} onChange={(event) => setConfirmation(event.target.value)} disabled={submitting} aria-invalid={Boolean(fieldErrors.password_confirmation)} aria-describedby={fieldErrors.password_confirmation ? 'registration-confirmation-error' : undefined} className={inputClass} />
              </Field>
              {error && <p role="alert" className="break-words rounded-lg border border-rose-400/30 bg-rose-400/10 px-3 py-2 text-sm text-rose-200">{error}</p>}
              <button type="submit" disabled={submitting} className="flex min-h-11 w-full items-center justify-center rounded-md bg-port-teal px-4 py-3 font-semibold text-port-bg hover:bg-port-teal/90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan disabled:cursor-wait disabled:opacity-60">
                {submitting ? 'Submitting request…' : 'Request account'}
              </button>
            </form>
            <p className="mt-6 text-center text-sm text-port-text-secondary">Already have access? <Link to="/login" className="font-medium text-port-teal underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-port-cyan">Sign in</Link></p>
          </>
        )}
      </section>
    </main>
  )
}

const inputClass = 'w-full rounded-md border border-port-border bg-port-bg px-4 py-3 text-port-primary outline-none focus:border-port-cyan focus:ring-2 focus:ring-port-cyan/20 disabled:opacity-60'

function Field({ label, id, error, hint, children }: { label: string; id: string; error?: string; hint?: string; children: ReactNode }) {
  return <div><label htmlFor={id} className="mb-2 block text-sm font-medium text-port-primary">{label}</label>{children}{hint && !error && <p id={`${id}-hint`} className="mt-1 text-xs text-port-muted">{hint}</p>}{error && <p id={`${id}-error`} className="mt-1 text-xs text-rose-200">{error}</p>}</div>
}
