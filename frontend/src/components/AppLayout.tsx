import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'

const navigation = [
  { to: '/', label: 'Overview', end: true },
  { to: '/system', label: 'System', end: false },
  { to: '/vessels', label: 'Vessels', end: false },
  { to: '/visits', label: 'Visits', end: false },
  { to: '/containers', label: 'Containers', end: false },
  { to: '/yard', label: 'Yard', end: false },
  { to: '/jobs', label: 'Jobs', end: false },
  { to: '/dispatches', label: 'Dispatches', end: false },
]

export function AppLayout() {
  const { logout } = useAuth()
  const navigate = useNavigate()

  function handleLogout() {
    logout()
    navigate('/login', { replace: true })
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-950/90">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-5">
          <Link to="/" className="flex items-center gap-3" aria-label="PortSync home">
            <span className="grid size-10 place-items-center rounded-xl bg-cyan-400 font-bold text-slate-950">P</span>
            <span>
              <span className="block text-lg font-semibold tracking-wide text-white">PortSync</span>
              <span className="block text-xs text-slate-400">Port resource platform</span>
            </span>
          </Link>
          <div className="flex items-center gap-3">
            <span className="hidden rounded-full border border-amber-400/30 bg-amber-400/10 px-3 py-1 text-xs font-medium text-amber-200 sm:inline-flex">
              Foundation modules
            </span>
            <button type="button" onClick={handleLogout} className="rounded-lg border border-slate-700 px-3 py-2 text-sm font-medium text-slate-200 hover:border-slate-500 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300">
              Sign out
            </button>
          </div>
        </div>
      </header>
      <div className="mx-auto grid max-w-7xl gap-8 px-6 py-8 md:grid-cols-[220px_1fr]">
        <nav aria-label="Primary navigation" className="space-y-2">
          {navigation.map(({ to, label, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                `block rounded-lg px-4 py-3 text-sm font-medium transition ${
                  isActive ? 'bg-slate-800 text-cyan-200' : 'text-slate-400 hover:bg-slate-900 hover:text-white'
                }`
              }
            >
              {label}
            </NavLink>
          ))}
          <p className="mt-6 rounded-lg border border-slate-800 px-4 py-3 text-xs leading-5 text-slate-500">
            Vessels, visits, containers, yard slots, jobs, and dispatches are available as read-only pages. Other operational modules are not available yet.
          </p>
        </nav>
        <main className="min-h-[60vh] rounded-2xl border border-slate-800 bg-slate-900/60 p-6 md:p-9">
          <Outlet />
        </main>
      </div>
      <footer className="border-t border-slate-800 px-6 py-5 text-center text-xs text-slate-500">
        PortSync · Vessel, visit, container, yard-slot, job, and dispatch records, read-only
      </footer>
    </div>
  )
}
