import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { StrictMode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AuthProvider, useAuth } from './AuthContext'
import { clearAccessToken, getAccessToken, setAccessToken } from '../api/tokenStore'

function response(payload: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: '',
    headers: { get: () => 'application/json' },
    text: async () => JSON.stringify(payload),
  } as unknown as Response
}

function Probe() {
  const auth = useAuth()
  return (
    <>
      <output data-testid="status">{auth.status}</output>
      <output data-testid="identity">{auth.user ? `${auth.user.id}:${auth.user.role}` : 'none'}</output>
      <output data-testid="operator-permission">{String(auth.hasRole('PORT_OPERATOR'))}</output>
      <output data-testid="admin-permission">{String(auth.hasRole('ADMIN'))}</output>
      <button onClick={auth.logout}>Logout</button>
      <button onClick={() => void auth.retrySessionCheck()}>Retry</button>
    </>
  )
}

function renderProvider() {
  return render(<AuthProvider><Probe /></AuthProvider>)
}

describe('AuthContext verified identity', () => {
  beforeEach(() => {
    clearAccessToken()
    vi.stubGlobal('fetch', vi.fn())
  })

  afterEach(() => {
    cleanup()
    clearAccessToken()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('starts unauthenticated without requesting or inferring a role', () => {
    renderProvider()
    expect(screen.getByTestId('status')).toHaveTextContent('unauthenticated')
    expect(screen.getByTestId('operator-permission')).toHaveTextContent('false')
    expect(fetch).not.toHaveBeenCalled()
  })

  it('shows an explicit loading state and grants only the verified PORT_OPERATOR role', async () => {
    setAccessToken('opaque-token-not-a-jwt')
    let resolveResponse!: (value: Response) => void
    vi.mocked(fetch).mockReturnValue(new Promise((resolve) => { resolveResponse = resolve }))
    renderProvider()
    expect(screen.getByTestId('status')).toHaveTextContent('checking')
    expect(screen.getByTestId('identity')).toHaveTextContent('none')
    expect(screen.getByTestId('operator-permission')).toHaveTextContent('false')

    resolveResponse(response({ id: 17, name: 'Operator', role: 'PORT_OPERATOR' }))
    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('authenticated'))
    expect(screen.getByTestId('identity')).toHaveTextContent('17:PORT_OPERATOR')
    expect(screen.getByTestId('operator-permission')).toHaveTextContent('true')
    expect(screen.getByTestId('admin-permission')).toHaveTextContent('false')
    expect(fetch).toHaveBeenCalledWith('/api/auth/me', expect.anything())
  })

  it.each(['ADMIN', 'EQUIPMENT_OPERATOR', 'YARD_OPERATOR', 'CUSTOMS_DISPATCH'] as const)(
    'does not grant PORT_OPERATOR permission to %s', async (role) => {
      setAccessToken('opaque-token')
      vi.mocked(fetch).mockResolvedValue(response({ id: 8, name: 'User', role }))
      renderProvider()
      await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('authenticated'))
      expect(screen.getByTestId('operator-permission')).toHaveTextContent('false')
    },
  )

  it('does not grant permissions when identity retrieval fails and supports retry', async () => {
    setAccessToken('opaque-token')
    vi.mocked(fetch)
      .mockRejectedValueOnce(new TypeError('network unavailable'))
      .mockResolvedValueOnce(response({ id: 5, name: 'Operator', role: 'PORT_OPERATOR' }))
    renderProvider()
    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('unavailable'))
    expect(screen.getByTestId('identity')).toHaveTextContent('none')
    expect(screen.getByTestId('operator-permission')).toHaveTextContent('false')
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(screen.getByTestId('operator-permission')).toHaveTextContent('true'))
  })

  it('clears the token and verified identity after an authenticated 401', async () => {
    setAccessToken('expired-token')
    vi.mocked(fetch)
      .mockResolvedValueOnce(response({ id: 9, name: 'Operator', role: 'PORT_OPERATOR' }))
      .mockResolvedValueOnce(response({ code: 'UNAUTHENTICATED', message: 'Expired', details: {} }, 401))
    renderProvider()
    await waitFor(() => expect(screen.getByTestId('operator-permission')).toHaveTextContent('true'))
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('unauthenticated'))
    expect(getAccessToken()).toBeNull()
    expect(screen.getByTestId('identity')).toHaveTextContent('none')
    expect(screen.getByTestId('operator-permission')).toHaveTextContent('false')
  })

  it('logout clears identity, role permission and the browser token', async () => {
    setAccessToken('valid-token')
    vi.mocked(fetch).mockResolvedValue(response({ id: 12, name: 'Operator', role: 'PORT_OPERATOR' }))
    renderProvider()
    await waitFor(() => expect(screen.getByTestId('operator-permission')).toHaveTextContent('true'))
    fireEvent.click(screen.getByRole('button', { name: 'Logout' }))
    expect(screen.getByTestId('status')).toHaveTextContent('unauthenticated')
    expect(screen.getByTestId('identity')).toHaveTextContent('none')
    expect(screen.getByTestId('operator-permission')).toHaveTextContent('false')
    expect(getAccessToken()).toBeNull()
  })

  it('deduplicates identity requests during StrictMode effect replay', async () => {
    setAccessToken('opaque-token')
    vi.mocked(fetch).mockResolvedValue(response({ id: 4, name: 'Operator', role: 'PORT_OPERATOR' }))
    render(<StrictMode><AuthProvider><Probe /></AuthProvider></StrictMode>)
    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('authenticated'))
    expect(fetch).toHaveBeenCalledTimes(1)
  })
})
