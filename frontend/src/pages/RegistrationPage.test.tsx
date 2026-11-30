import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { clearAccessToken, getAccessToken } from '../api/tokenStore'
import { RegistrationPage } from './RegistrationPage'

function jsonResponse(payload: unknown, status = 200): Response {
  return { ok: status >= 200 && status < 300, status, statusText: '', headers: { get: () => 'application/json' }, text: async () => JSON.stringify(payload) } as unknown as Response
}

function renderPage() {
  return render(<MemoryRouter initialEntries={['/register']}><Routes><Route path="/register" element={<RegistrationPage />} /><Route path="/login" element={<h1>Sign in</h1>} /></Routes></MemoryRouter>)
}

describe('public registration page', () => {
  beforeEach(() => { clearAccessToken(); vi.stubGlobal('fetch', vi.fn()) })
  afterEach(() => { cleanup(); clearAccessToken(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

  it('submits the backend registration contract and shows pending without logging in', async () => {
    const user = userEvent.setup()
    vi.mocked(fetch).mockResolvedValue(jsonResponse({ message: 'If this registration can be accepted, it is awaiting administrator review.', account_status: 'PENDING' }, 202))
    renderPage()
    await user.type(screen.getByLabelText('Full name'), '  New User  ')
    await user.type(screen.getByLabelText('Email'), 'user@example.test')
    await user.type(screen.getByLabelText('Password'), 'correct horse battery staple')
    await user.type(screen.getByLabelText('Confirm password'), 'correct horse battery staple')
    await user.click(screen.getByRole('button', { name: 'Request account' }))

    expect(await screen.findByRole('heading', { name: 'Pending administrator approval' })).toBeInTheDocument()
    expect(screen.getByText(/You are not signed in/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Return to sign in' })).toHaveAttribute('href', '/login')
    expect(getAccessToken()).toBeNull()
    expect(fetch).toHaveBeenCalledWith('/api/auth/register', expect.objectContaining({ method: 'POST', body: JSON.stringify({ name: 'New User', email: 'user@example.test', password: 'correct horse battery staple', password_confirmation: 'correct horse battery staple' }) }))
  })

  it('rejects invalid fields before sending a request', async () => {
    const user = userEvent.setup()
    renderPage()
    await user.type(screen.getByLabelText('Full name'), 'Person')
    await user.type(screen.getByLabelText('Email'), 'bad-email')
    await user.type(screen.getByLabelText('Password'), 'short')
    await user.type(screen.getByLabelText('Confirm password'), 'different')
    await user.click(screen.getByRole('button', { name: 'Request account' }))
    expect(screen.getByText('Password must be 12–128 characters.')).toBeInTheDocument()
    expect(screen.getByText('Passwords do not match.')).toBeInTheDocument()
    expect(screen.getByText('Enter a valid email address.')).toBeInTheDocument()
    expect(fetch).not.toHaveBeenCalled()
  })

  it('shows safe server validation and duplicate-email pending response without account disclosure', async () => {
    const user = userEvent.setup()
    vi.mocked(fetch).mockResolvedValueOnce(jsonResponse({ code: 'VALIDATION_ERROR', message: 'Request validation failed', details: { errors: [{ loc: ['body', 'email'], msg: 'email address is invalid', type: 'value_error' }] } }, 422))
    renderPage()
    await user.type(screen.getByLabelText('Full name'), 'Person')
    await user.type(screen.getByLabelText('Email'), 'person@example.test')
    await user.type(screen.getByLabelText('Password'), 'correct horse battery staple')
    await user.type(screen.getByLabelText('Confirm password'), 'correct horse battery staple')
    await user.click(screen.getByRole('button', { name: 'Request account' }))
    expect(await screen.findByText('Please check this email.')).toBeInTheDocument()
    expect(screen.getByLabelText('Email')).toHaveAttribute('aria-invalid', 'true')

    vi.mocked(fetch).mockResolvedValueOnce(jsonResponse({ message: 'If this registration can be accepted, it is awaiting administrator review.', account_status: 'PENDING' }, 202))
    await user.clear(screen.getByLabelText('Email'))
    await user.type(screen.getByLabelText('Email'), 'existing@example.test')
    await user.click(screen.getByRole('button', { name: 'Request account' }))
    expect(await screen.findByRole('heading', { name: 'Pending administrator approval' })).toBeInTheDocument()
  })

  it('reports network failure and keeps the form usable', async () => {
    const user = userEvent.setup()
    vi.mocked(fetch).mockRejectedValue(new TypeError('network down'))
    renderPage()
    await user.type(screen.getByLabelText('Full name'), 'Person')
    await user.type(screen.getByLabelText('Email'), 'person@example.test')
    await user.type(screen.getByLabelText('Password'), 'correct horse battery staple')
    await user.type(screen.getByLabelText('Confirm password'), 'correct horse battery staple')
    await user.click(screen.getByRole('button', { name: 'Request account' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('PortSync could not be reached.')
    await waitFor(() => expect(screen.getByRole('button', { name: 'Request account' })).toBeEnabled())
  })
})
