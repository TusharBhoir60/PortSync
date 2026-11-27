import { Link, NavLink, Outlet } from 'react-router-dom'

const navigation = [
  { to: '/', label: 'Overview', end: true },
  { to: '/system', label: 'System', end: false },
]

export function AppLayout() {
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
          <span className="rounded-full border border-amber-400/30 bg-amber-400/10 px-3 py-1 text-xs font-medium text-amber-200">
            Foundation milestone
          </span>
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
        </nav>
        <main className="min-h-[60vh] rounded-2xl border border-slate-800 bg-slate-900/60 p-6 md:p-9">
          <Outlet />
        </main>
      </div>
      <footer className="border-t border-slate-800 px-6 py-5 text-center text-xs text-slate-500">
        PortSync · Foundation services only
      </footer>
    </div>
  )
}
