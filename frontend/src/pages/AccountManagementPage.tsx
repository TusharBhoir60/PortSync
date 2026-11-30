import { useCallback, useEffect, useState } from 'react'
import { ApiError } from '../api/client'
import { approveAccount, deactivateAccount, listAccounts, reactivateAccount, rejectAccount } from '../api/services/accounts'
import type { AccountStatus, UserAccount, UserRole } from '../types/api'

const statuses: AccountStatus[] = ['PENDING', 'ACTIVE', 'REJECTED', 'DISABLED']
const roles: UserRole[] = ['PORT_OPERATOR', 'EQUIPMENT_OPERATOR', 'YARD_OPERATOR', 'CUSTOMS_DISPATCH', 'ADMIN']

function messageFor(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 0) return 'PortSync could not be reached. Check the connection and try again.'
    if (error.status === 403) return 'Your account is not authorized to manage users.'
    return error.message || 'The account request could not be completed.'
  }
  return 'The account request could not be completed. Try again.'
}

export function AccountManagementPage() {
  const [filter, setFilter] = useState<AccountStatus>('PENDING')
  const [accounts, setAccounts] = useState<UserAccount[]>([])
  const [page, setPage] = useState(1)
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [selectedRoles, setSelectedRoles] = useState<Record<number, UserRole | ''>>({})
  const [busyId, setBusyId] = useState<number | null>(null)

  const load = useCallback(async (nextPage = 1, background = false) => {
    if (background) setRefreshing(true)
    else setLoading(true)
    setError(null)
    try {
      const result = await listAccounts(filter, nextPage)
      setAccounts(result.items)
      setPage(result.page)
      setTotal(result.total)
    } catch (reason) {
      setError(messageFor(reason))
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [filter])

  useEffect(() => { void load(1) }, [load])

  async function performAction(account: UserAccount, action: 'approve' | 'reject' | 'deactivate' | 'reactivate') {
    if (busyId !== null) return
    const role = selectedRoles[account.id]
    if (action === 'approve' && !role) {
      setActionError(`Choose a role before approving ${account.name}.`)
      return
    }
    const prompts = {
      approve: `Approve ${account.name} and grant the selected role?`,
      reject: `Reject the pending registration for ${account.name}?`,
      deactivate: `Disable ${account.name}'s active account?`,
      reactivate: `Reactivate ${account.name}'s account with its existing role?`,
    }
    if (!window.confirm(prompts[action])) return

    setBusyId(account.id)
    setActionError(null)
    setNotice(null)
    try {
      if (action === 'approve') await approveAccount(account.id, role as UserRole)
      if (action === 'reject') await rejectAccount(account.id)
      if (action === 'deactivate') await deactivateAccount(account.id)
      if (action === 'reactivate') await reactivateAccount(account.id)
      setNotice(`Account ${action === 'approve' ? 'approved' : action === 'reject' ? 'rejected' : action === 'deactivate' ? 'disabled' : 'reactivated'}.`)
      await load(page, true)
    } catch (reason) {
      setActionError(messageFor(reason))
    } finally {
      setBusyId(null)
    }
  }

  const lastPage = Math.max(1, Math.ceil(total / 100))

  return (
    <section className="space-y-6" aria-labelledby="account-management-title">
      <header className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div><p className="text-xs font-semibold uppercase tracking-[0.2em] text-port-cyan">Administration</p><h1 id="account-management-title" className="mt-2 text-2xl font-semibold text-white">Account management</h1><p className="mt-2 max-w-2xl text-sm text-port-text-secondary">Review account states and manage access. Changes are applied by the backend and recorded in its audit events.</p></div>
        <label className="grid gap-1 text-sm text-port-primary">Account status
          <select aria-label="Filter account status" value={filter} onChange={(event) => { setFilter(event.target.value as AccountStatus); setPage(1); setNotice(null) }} className="min-h-11 rounded-md border border-port-border bg-port-bg px-3 text-port-primary focus-visible:outline-2 focus-visible:outline-port-cyan">
            {statuses.map((status) => <option key={status} value={status}>{status}</option>)}
          </select>
        </label>
      </header>

      {notice && <p role="status" className="rounded-md border border-emerald-400/30 bg-emerald-400/10 px-4 py-3 text-sm text-emerald-100">{notice}</p>}
      {actionError && <p role="alert" className="rounded-md border border-rose-400/30 bg-rose-400/10 px-4 py-3 text-sm text-rose-100">{actionError}</p>}
      {error && <div role="alert" className="rounded-md border border-rose-400/30 bg-rose-400/10 px-4 py-3 text-sm text-rose-100"><p>{error}</p><button type="button" onClick={() => void load(page)} className="mt-2 underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-port-cyan">Retry</button></div>}
      {loading ? <p role="status" aria-live="polite" className="py-8 text-center text-sm text-port-text-secondary">Loading accounts…</p> : !error && accounts.length === 0 ? <p className="rounded-md border border-port-border bg-port-bg/50 px-4 py-8 text-center text-sm text-port-text-secondary">No {filter.toLowerCase()} accounts found.</p> : !error && (
        <>
          <div className="overflow-x-auto rounded-md border border-port-border" tabIndex={0} aria-label="Account results table; scroll horizontally if needed">
            <table className="w-full min-w-[720px] border-collapse text-left text-sm">
              <thead className="bg-port-bg text-xs uppercase tracking-wide text-port-muted"><tr><th scope="col" className="px-4 py-3">Account</th><th scope="col" className="px-4 py-3">Role</th><th scope="col" className="px-4 py-3">Status</th><th scope="col" className="px-4 py-3">Actions</th></tr></thead>
              <tbody className="divide-y divide-port-border">
                {accounts.map((account) => <tr key={account.id}>
                  <td className="px-4 py-4"><p className="font-medium text-white">{account.name}</p><p className="mt-1 break-all text-xs text-port-text-secondary">{account.email}</p><p className="mt-1 text-xs text-port-muted">ID {account.id}</p></td>
                  <td className="px-4 py-4 text-port-primary">{account.role ?? 'Unassigned'}</td>
                  <td className="px-4 py-4"><span className="rounded border border-port-border px-2 py-1 text-xs text-port-primary">{account.account_status}</span></td>
                  <td className="px-4 py-4">
                    {account.account_status === 'PENDING' && <div className="flex min-w-64 flex-wrap items-center gap-2">
                      <label className="sr-only" htmlFor={`role-${account.id}`}>Role for {account.name}</label>
                      <select id={`role-${account.id}`} aria-label={`Role for ${account.name}`} value={selectedRoles[account.id] ?? ''} onChange={(event) => setSelectedRoles((current) => ({ ...current, [account.id]: event.target.value as UserRole | '' }))} disabled={busyId !== null} className="min-h-10 rounded border border-port-border bg-port-bg px-2 text-xs text-port-primary focus-visible:outline-2 focus-visible:outline-port-cyan"><option value="">Choose role</option>{roles.map((role) => <option key={role} value={role}>{role}</option>)}</select>
                      <button type="button" disabled={busyId !== null} onClick={() => void performAction(account, 'approve')} className={actionButtonClass}>Approve</button>
                      <button type="button" disabled={busyId !== null} onClick={() => void performAction(account, 'reject')} className={secondaryButtonClass}>Reject</button>
                    </div>}
                    {account.account_status === 'ACTIVE' && <button type="button" disabled={busyId !== null} onClick={() => void performAction(account, 'deactivate')} className={secondaryButtonClass}>Disable</button>}
                    {account.account_status === 'DISABLED' && <button type="button" disabled={busyId !== null} onClick={() => void performAction(account, 'reactivate')} className={actionButtonClass}>Reactivate</button>}
                    {busyId === account.id && <span role="status" className="ml-2 text-xs text-port-muted">Saving…</span>}
                  </td>
                </tr>)}
              </tbody>
            </table>
          </div>
          <div className="flex flex-col gap-3 text-sm text-port-text-secondary sm:flex-row sm:items-center sm:justify-between">
            <p>{total} account{total === 1 ? '' : 's'} · page {page} of {lastPage}{refreshing ? ' · refreshing' : ''}</p>
            <div className="flex gap-2"><button type="button" disabled={page <= 1 || refreshing} onClick={() => void load(page - 1)} className={pagerButtonClass}>Previous</button><button type="button" disabled={page >= lastPage || refreshing} onClick={() => void load(page + 1)} className={pagerButtonClass}>Next</button><button type="button" disabled={refreshing} onClick={() => void load(page, true)} className={pagerButtonClass}>Refresh</button></div>
          </div>
        </>
      )}
    </section>
  )
}

const actionButtonClass = 'min-h-10 rounded bg-port-teal px-3 text-xs font-semibold text-port-bg hover:bg-port-teal/90 focus-visible:outline-2 focus-visible:outline-port-cyan disabled:opacity-50'
const secondaryButtonClass = 'min-h-10 rounded border border-port-border px-3 text-xs font-semibold text-port-primary hover:bg-port-elevated focus-visible:outline-2 focus-visible:outline-port-cyan disabled:opacity-50'
const pagerButtonClass = 'min-h-10 rounded border border-port-border px-3 text-xs font-medium text-port-primary hover:bg-port-elevated focus-visible:outline-2 focus-visible:outline-port-cyan disabled:cursor-not-allowed disabled:opacity-50'
