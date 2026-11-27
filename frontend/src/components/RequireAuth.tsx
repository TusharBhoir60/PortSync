import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'

export function RequireAuth() {
  const { status, error, retrySessionCheck } = useAuth()
  const location = useLocation()

  if (status === 'checking') {
    return <div className="grid min-h-screen place-items-center bg-slate-950 px-6 text-slate-200" role="status">Checking your PortSync session…</div>
  }
  if (status === 'unavailable') {
    return (
      <div className="grid min-h-screen place-items-center bg-slate-950 px-6 text-slate-100">
        <section className="max-w-md rounded-2xl border border-slate-800 bg-slate-900 p-8" aria-labelledby="session-check-title">
          <h1 id="session-check-title" className="text-xl font-semibold">Session could not be verified</h1>
          <p className="mt-3 text-sm text-slate-300">{error ?? 'The PortSync API is currently unavailable.'}</p>
          <button type="button" onClick={() => void retrySessionCheck()} className="mt-6 rounded-lg bg-cyan-300 px-4 py-2 font-semibold text-slate-950 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-200">
            Retry
          </button>
        </section>
      </div>
    )
  }
  if (status !== 'authenticated') {
    return <Navigate to="/login" replace state={{ from: location }} />
  }
  return <Outlet />
}
