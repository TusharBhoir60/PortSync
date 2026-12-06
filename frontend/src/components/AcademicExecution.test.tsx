import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as AcademicExecModule from './AcademicExecution'
import { AcademicPlans, ApproveProposal } from './AcademicExecution'
import { AuthProvider } from '../auth/AuthContext'
import { clearAccessToken, setAccessToken } from '../api/tokenStore'
import type { DispatchRecord, UserRole } from '../types/api'

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })
}

function renderWithAuth(ui: React.ReactElement, role: UserRole) {
  setAccessToken('academic-test-token')
  const fetchMock = vi.fn((input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(String(input), 'http://localhost')
    if (url.pathname.endsWith('/auth/me')) {
      return Promise.resolve(json({ id: 7, name: `Test ${role}`, role }))
    }
    return Promise.resolve(handlerRef.current(url, init))
  })
  vi.stubGlobal('fetch', fetchMock)
  render(
    <MemoryRouter>
      <AuthProvider>{ui}</AuthProvider>
    </MemoryRouter>,
  )
  return fetchMock
}

const handlerRef: { current: (url: URL, init: RequestInit) => Response | Promise<Response> } = {
  current: () => json([]),
}

const samplePlan = {
  plan_id: 41,
  status: 'APPROVED',
  approved_by: 7,
  approved_at: '2026-12-06T01:00:00Z',
  clock: '2026-12-06T01:00:00Z',
  job_status: 'PLANNED',
  resource_status: 'RESERVED',
  reservation_id: 91,
  reservation_status: 'ACTIVE',
  container_id: 'R5-C1',
  assignment: {
    job_id: 12,
    resource_id: 'RB1',
    starts_at: '2026-12-06T01:05:00Z',
    ends_at: '2026-12-06T01:08:00Z',
    duration_profile_id: 1,
    duration_profile_version: 1,
  },
}

describe('AcademicExecution components', () => {
  beforeEach(() => {
    if (!HTMLDialogElement.prototype.showModal) {
      HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
      HTMLDialogElement.prototype.close = function () { this.removeAttribute('open') }
    }
  })

  afterEach(() => {
    cleanup()
    clearAccessToken()
    vi.unstubAllGlobals()
  })

  it('shows proposal approval only for PORT_OPERATOR, confirms, and renders persisted plan summary', async () => {
    const user = userEvent.setup()
    handlerRef.current = (_url, init) => {
      if (init.method === 'POST') return json(samplePlan)
      return json([])
    }

    // Non-operator sees no approval button
    const nonOp = renderWithAuth(<ApproveProposal token="signed-token" />, 'CUSTOMS_DISPATCH')
    await waitFor(() => expect(nonOp).toHaveBeenCalled())
    expect(screen.queryByRole('button', { name: 'Approve academic plan' })).not.toBeInTheDocument()
    cleanup()

    renderWithAuth(<ApproveProposal token="signed-token" />, 'PORT_OPERATOR')
    const button = await screen.findByRole('button', { name: 'Approve academic plan' })
    await user.click(button)
    const dialog = within(screen.getByRole('dialog'))
    expect(dialog.getByText(/No physical equipment commands will be issued/i)).toBeInTheDocument()
    await user.click(dialog.getByRole('button', { name: 'Approve academic plan' }))

    const status = await screen.findByRole('status')
    expect(status).toHaveTextContent('Approved academic plan 41 · APPROVED · RB1 (ACTIVE) · SYNTHETIC')
    expect(screen.getByRole('link', { name: /View simulated assignment on Job 12/i })).toHaveAttribute('href', '/jobs/12')
  })

  it('surfaces stale-proposal 409 conflicts during approval', async () => {
    const user = userEvent.setup()
    handlerRef.current = () => json({ code: 'CONFLICT', message: 'Proposal is stale. Recheck eligibility.', details: {} }, 409)
    renderWithAuth(<ApproveProposal token="stale-token" />, 'PORT_OPERATOR')
    await user.click(await screen.findByRole('button', { name: 'Approve academic plan' }))
    const dialog = within(screen.getByRole('dialog'))
    await user.click(dialog.getByRole('button', { name: 'Approve academic plan' }))
    expect(await dialog.findByRole('alert')).toHaveTextContent('Proposal is stale. Recheck eligibility.')
  })

  it('controls step/start/complete/cancel buttons by simulation clock and job state', async () => {
    const user = userEvent.setup()
    let currentPlan = { ...samplePlan }
    const refresh = vi.fn()
    handlerRef.current = (url, init) => {
      if (init.method === 'POST' && url.pathname.endsWith('/transition/step')) {
        currentPlan = { ...currentPlan, clock: '2026-12-06T01:05:00Z' }
        return json(currentPlan)
      }
      if (init.method === 'POST' && url.pathname.endsWith('/transition/start')) {
        currentPlan = { ...currentPlan, job_status: 'ACTIVE', resource_status: 'OPERATING' }
        return json(currentPlan)
      }
      return json([currentPlan])
    }

    renderWithAuth(<AcademicPlans jobId={12} refresh={refresh} />, 'PORT_OPERATOR')
    expect(await screen.findByText(/Simulated execution only/i)).toBeInTheDocument()
    expect(await screen.findByText(/wall clock/i)).toBeInTheDocument()
    expect(screen.getByText(/logical simulation clock/i)).toBeInTheDocument()

    // Before start boundary: step and cancel allowed; start and complete hidden
    expect(screen.getByRole('button', { name: 'Advance simulated time' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Cancel planned job' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Start simulated job' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Complete simulated job' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Advance simulated time' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Advance simulated time' }))

    // At start boundary: Start allowed
    const startBtn = await screen.findByRole('button', { name: 'Start simulated job' })
    expect(startBtn).toBeInTheDocument()
    await user.click(startBtn)
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Start simulated job' }))

    expect(await screen.findByText(/OPERATING/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel planned job' })).not.toBeInTheDocument()
    expect(refresh).toHaveBeenCalled()
  })

  it('enforces CUSTOMS_DISPATCH and completed-staging prerequisites for simulated rail handoff', async () => {
    const user = userEvent.setup()
    const dispatch: DispatchRecord = {
      id: 55,
      container_id: 'R5-C1',
      mode: 'RAIL',
      bay_id: 'RB1',
      destination: 'RAIL_OUT',
      planned_at: '2026-12-06T01:30:00Z',
      actual_at: null,
      status: 'PENDING',
    }
    let currentPlan: typeof samplePlan & { dispatch_id?: number } = {
      ...samplePlan,
      job_status: 'PLANNED',
      reservation_status: 'ACTIVE',
      resource_status: 'RESERVED',
    }
    handlerRef.current = (url, init) => {
      if (init.method === 'POST' && url.pathname.endsWith('/dispatches/55/handoff/41')) {
        currentPlan = { ...currentPlan, dispatch_id: 55 }
        return json(currentPlan)
      }
      return json([currentPlan])
    }

    // While job is PLANNED, prerequisites are unmet
    renderWithAuth(<AcademicPlans dispatch={dispatch} />, 'CUSTOMS_DISPATCH')
    expect(await screen.findByText(/Unmet prerequisites/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Confirm simulated rail handoff' })).not.toBeInTheDocument()
    cleanup()

    // Once job is COMPLETED on RB1, CUSTOMS_DISPATCH can confirm handoff
    currentPlan = { ...samplePlan, job_status: 'COMPLETED', reservation_status: 'COMPLETED', resource_status: 'AVAILABLE' }
    renderWithAuth(<AcademicPlans dispatch={dispatch} />, 'CUSTOMS_DISPATCH')
    const handoffBtn = await screen.findByRole('button', { name: 'Confirm simulated rail handoff' })
    await user.click(handoffBtn)
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Confirm simulated rail handoff' }))

    expect(await screen.findByText(/Simulated rail handoff confirmed for Dispatch 55/i)).toBeInTheDocument()
    expect(AcademicExecModule).toBeDefined()
  })
})
