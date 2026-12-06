import { createContext, useCallback, useContext, useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { ApiError, getValidationIssues } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'
import { useApiQuery } from '../../hooks/useApiQuery'
import type { Page, UserRole } from '../../types/api'

export const actionButton = 'rounded-lg border border-cyan-300/40 px-3 py-2 text-sm font-medium text-cyan-200 hover:bg-cyan-300/10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-300 disabled:opacity-50'
const inputStyle = 'w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus-visible:outline-2 focus-visible:outline-cyan-300'
const FieldErrors = createContext<Record<string, string>>({})

export class FieldError extends Error {
  constructor(readonly field: string, message: string) { super(message) }
}

export function readField(form: FormData, name: string): string {
  return String(form.get(name) ?? '').trim()
}

export function readDate(form: FormData, name: string, original?: string | null): string | null {
  const value = readField(form, name)
  if (!value) return null
  if (original && Date.parse(value + 'Z') === Date.parse(localInput(original) + 'Z')) return original
  const parsed = new Date(value)
  if (!Number.isFinite(parsed.getTime())) throw new FieldError(name, 'Enter a valid local date and time.')
  return parsed.toISOString()
}

export function localInput(value?: string | null): string {
  if (!value) return ''
  const date = new Date(value)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 23)
}

export function changedFields<T extends object>(next: T, original: Partial<T>): Partial<T> {
  return Object.fromEntries(Object.entries(next).filter(([key, value]) =>
    value !== original[key as keyof T],
  )) as Partial<T>
}

export function readPosition(form: FormData): Record<string, unknown> | null {
  const value = readField(form, 'position')
  if (!value) return null
  try {
    const parsed: unknown = JSON.parse(value)
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) return parsed as Record<string, unknown>
  } catch {
    // The same field message covers parse errors and invalid JSON shapes.
  }
  throw new FieldError('position', 'Enter a JSON object or leave position empty.')
}

interface ActionProps {
  role: UserRole
  label: string
  success: string
  submit: (values: FormData) => Promise<unknown>
  onSaved: () => void
  reload?: () => void
  confirmation?: string
  children?: ReactNode
}

export function RecordAction(props: ActionProps) {
  const { hasRole, user } = useAuth()
  const [open, setOpen] = useState(false)
  const [notice, setNotice] = useState('')
  if (!hasRole(props.role) || user?.evaluation_mvp) return null
  return (
    <div className="min-w-0">
      <button type="button" className={actionButton} onClick={() => { setNotice(''); setOpen(true) }}>{props.label}</button>
      {open && <ActionDialog {...props} close={() => setOpen(false)} saved={() => {
        setOpen(false)
        setNotice(props.success)
        props.onSaved()
      }} />}
      {notice && <p role="status" className="mt-2 text-sm text-cyan-200">{notice}</p>}
    </div>
  )
}

function ActionDialog({ label, submit, confirmation, reload, children, close, saved }: ActionProps & {
  close: () => void
  saved: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const saving = useRef(false)
  const heading = useId()
  const [pending, setPending] = useState(false)
  const [message, setMessage] = useState('')
  const [issues, setIssues] = useState<Record<string, string>>({})
  const [stale, setStale] = useState(false)
  useEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => element?.close()
  }, [])

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (saving.current || stale) return
    const form = new FormData(event.currentTarget)
    saving.current = true
    setPending(true)
    setMessage('')
    setIssues({})
    try {
      if (await submit(form) === false) {
        setMessage('Change at least one field before saving.')
        return
      }
      saved()
    } catch (error) {
      if (error instanceof FieldError) {
        setIssues({ [error.field]: error.message })
        setMessage('Check the highlighted field.')
      } else if (error instanceof ApiError) {
        const validation = getValidationIssues(error)
        setIssues(Object.fromEntries(validation.filter(issue => issue.path[0] === 'body' && issue.path.length > 1)
          .map(issue => [String(issue.path[1]), issue.message])))
        setMessage(validation.filter(issue => issue.path.length <= 1 || issue.path[0] !== 'body')
          .map(issue => issue.message).join(' ') || error.message)
        setStale(error.code === 'STALE_VERSION' || (error.status === 404 && !!reload))
      } else {
        setMessage('The record could not be saved.')
      }
    } finally {
      saving.current = false
      setPending(false)
    }
  }

  return (
    <dialog ref={dialog} aria-labelledby={heading} onCancel={event => {
      event.preventDefault()
      if (!saving.current) close()
    }} className="m-auto max-h-[90dvh] w-[calc(100%-2rem)] max-w-xl overflow-y-auto rounded-xl border border-slate-700 bg-slate-950 p-4 text-slate-100 backdrop:bg-slate-950/75 sm:p-6">
      <h2 id={heading} className="mb-4 text-lg font-semibold">{label}</h2>
      <form onSubmit={save} className="space-y-4" aria-busy={pending}>
        {confirmation && <p className="text-sm text-slate-300">{confirmation}</p>}
        <FieldErrors.Provider value={issues}>
          <fieldset disabled={pending || stale} className="grid min-w-0 gap-3 sm:grid-cols-2">
            {children}
          </fieldset>
        </FieldErrors.Provider>
        {message && <p role="alert" className="text-sm text-rose-200">{message}</p>}
        <div className="flex flex-wrap gap-2">
          <button type="button" className={actionButton} disabled={pending} onClick={close}>Close</button>
          {stale && reload
            ? <button type="button" className={actionButton} onClick={() => { close(); reload() }}>Reload record</button>
            : <button type="submit" className={actionButton} disabled={pending || stale}>{pending ? 'Saving…' : confirmation ? label : 'Save'}</button>}
        </div>
      </form>
    </dialog>
  )
}

interface Option { value: string; label: string }
interface FieldProps {
  name: string
  label: string
  value?: string | number | null
  required?: boolean
  type?: string
  min?: number
  max?: number
  step?: number | 'any'
  maxLength?: number
  pattern?: string
  options?: Option[]
  onChange?: (value: string) => void
}

export function options<T extends string>(values: readonly T[]): Option[] {
  return values.map(value => ({ value, label: value }))
}

export function RecordField({ name, label, value, options: choices, onChange, ...attributes }: FieldProps) {
  const id = useId()
  const error = useContext(FieldErrors)[name]
  const common = { id, name, className: inputStyle, 'aria-invalid': !!error,
    'aria-describedby': error ? id + '-error' : undefined }
  const valueProps = onChange ? { value: value ?? '' } : { defaultValue: value ?? '' }
  return (
    <div className="min-w-0 space-y-1">
      <label htmlFor={id} className="block text-sm text-slate-300">{label}</label>
      {choices ? (
        <select {...common} {...valueProps} required={attributes.required}
          onChange={event => onChange?.(event.target.value)}>
          {choices.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
        </select>
      ) : attributes.type === 'textarea' ? (
        <textarea {...common} {...valueProps} rows={3} />
      ) : (
        <input {...common} {...attributes} {...valueProps} />
      )}
      {error && <p id={id + '-error'} className="text-sm text-rose-200">{error}</p>}
    </div>
  )
}

export function RecordDate({ name, label, value, required }: Pick<FieldProps, 'name' | 'label' | 'required'> & { value?: string | null }) {
  return <RecordField name={name} label={label + ' (local time)'} type="datetime-local" step={0.001} value={localInput(value)} required={required} />
}

export function RecordReference<T>({ name, label, initial, required, list, option }: {
  name: string
  label: string
  initial?: string | number | null
  required?: boolean
  list: (page: number, signal: AbortSignal) => Promise<Page<T>>
  option: (record: T) => Option
}) {
  const [page, setPage] = useState(1)
  const [selected, setSelected] = useState(String(initial ?? ''))
  const load = useCallback((signal: AbortSignal) => list(page, signal), [list, page])
  const { data, loading, error, refetch } = useApiQuery(load)
  const rows = data?.items.map(option) ?? []
  const choices = [{ value: '', label: required ? 'Select a record' : 'None' }, ...rows]
  if (selected && !rows.some(row => row.value === selected)) choices.push({ value: selected, label: selected })
  return (
    <div className="min-w-0 space-y-1">
      <RecordField name={name} label={label} value={selected} options={choices} required={required} onChange={setSelected} />
      {loading && <p role="status" className="text-xs text-slate-300">Loading options…</p>}
      {error && <p role="alert" className="text-xs text-rose-200">{error.message} <button type="button" className="underline" onClick={refetch}>Retry options</button></p>}
      {data && data.total > data.page_size && <div className="flex flex-wrap items-center gap-2 text-xs">
        <button type="button" className={actionButton} disabled={loading || page === 1} onClick={() => setPage(page - 1)}>Previous {label.toLowerCase()} options</button>
        <button type="button" className={actionButton} disabled={loading || page * data.page_size >= data.total} onClick={() => setPage(page + 1)}>Next {label.toLowerCase()} options</button>
      </div>}
    </div>
  )
}
