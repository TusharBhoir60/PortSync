import { useEffect, useRef, useState, type ReactNode, type SVGProps } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { useBackendReadiness } from '../hooks/useBackendReadiness'
import type { BackendReadinessState } from '../types/system'

type IconName = 'overview' | 'vessels' | 'visits' | 'containers' | 'yard' | 'jobs' | 'dispatches' | 'optimization' | 'accounts' | 'system' | 'collapse' | 'menu' | 'logout'

const navigation: { to: string; label: string; icon: IconName; end?: boolean }[] = [
  { to: '/', label: 'Operations Center', icon: 'overview', end: true },
  { to: '/vessels', label: 'Vessels', icon: 'vessels' },
  { to: '/visits', label: 'Visits', icon: 'visits' },
  { to: '/containers', label: 'Containers', icon: 'containers' },
  { to: '/yard', label: 'Yard', icon: 'yard' },
  { to: '/jobs', label: 'Jobs', icon: 'jobs' },
  { to: '/dispatches', label: 'Dispatches', icon: 'dispatches' },
  { to: '/optimization', label: 'Optimization', icon: 'optimization' },
  { to: '/accounts', label: 'Account management', icon: 'accounts' },
  { to: '/resources', label: 'Resources', icon: 'yard' },
]

const pageTitles: Record<string, string> = {
  '/': 'Operations Center',
  '/system': 'System',
  '/vessels': 'Vessels',
  '/visits': 'Vessel visits',
  '/containers': 'Containers',
  '/yard': 'Yard slots',
  '/jobs': 'Jobs',
  '/dispatches': 'Dispatches',
  '/resources': 'Resources',
  '/optimization': 'Optimization proposal',
  '/accounts': 'Account management',
}

const detailPageTitles: Array<{ match: RegExp; title: string }> = [
  { match: /^\/vessels\/[^/]+$/, title: 'Vessel details' },
  { match: /^\/visits\/[^/]+$/, title: 'Visit details' },
  { match: /^\/containers\/[^/]+$/, title: 'Container details' },
  { match: /^\/yard\/[^/]+$/, title: 'Yard slot details' },
  { match: /^\/jobs\/[^/]+$/, title: 'Job details' },
  { match: /^\/dispatches\/[^/]+$/, title: 'Dispatch details' },
  { match: /^\/resources\/[^/]+$/, title: 'Resource details' },
]

export function pageTitleForPath(pathname: string): string {
  const normalizedPath = pathname.replace(/\/+$/, '') || '/'
  if (pageTitles[normalizedPath]) return pageTitles[normalizedPath]
  return detailPageTitles.find(({ match }) => match.test(normalizedPath))?.title ?? 'Page not found'
}

function readinessLabel(state: BackendReadinessState['connection']): string {
  return {
    checking: 'Checking',
    ready: 'Ready',
    degraded: 'Degraded',
    unreachable: 'Unreachable',
    unknown: 'Unknown',
  }[state]
}

function readinessColor(state: BackendReadinessState['connection']): string {
  return {
    checking: 'bg-port-muted',
    ready: 'bg-port-success',
    degraded: 'bg-port-warning',
    unreachable: 'bg-port-critical',
    unknown: 'bg-port-muted',
  }[state]
}

function Icon({ name, ...props }: SVGProps<SVGSVGElement> & { name: IconName }) {
  const shared = { fill: 'none', stroke: 'currentColor', strokeWidth: 1.7, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const }
  const shapes: Record<IconName, ReactNode> = {
    overview: <><path d="M3 13h8V3H3zM13 21h8V11h-8zM13 3h8v4h-8zM3 17h8v4H3z" /></>,
    vessels: <><path d="M3 16h18l-2.1 3.2a2 2 0 0 1-1.7.8H6a2 2 0 0 1-1.7-.8L2 16h1Z" /><path d="M6 16V8h12v8M9 8V5h6v3M2 21c1.3-.8 2.3-.8 3.6 0s2.3.8 3.6 0 2.3-.8 3.6 0 2.3.8 3.6 0 2.3-.8 3.6 0 2.3.8 3.6 0" /></>,
    visits: <><path d="M4 5h16v15H4zM8 3v4M16 3v4M4 9h16" /><path d="m9 15 2 2 4-4" /></>,
    containers: <><path d="m12 3 9 5-9 5-9-5 9-5Z" /><path d="m3 12 9 5 9-5M3 16l9 5 9-5M12 8v5" /></>,
    yard: <><path d="M3 20h18M5 20V8h5v12M14 20V4h5v16M5 11h5M14 8h5M14 12h5M14 16h5" /></>,
    jobs: <><path d="M9 5h11v16H5V5h2" /><path d="M9 3h6v4H9zM8 12h8M8 16h8" /><path d="m6 12 1 1 2-2" /></>,
    dispatches: <><path d="M3 7h11v11H3zM14 11h4l3 3v4h-7z" /><circle cx="7.5" cy="19" r="1.5" /><circle cx="17.5" cy="19" r="1.5" /><path d="M5 10h6M5 13h4" /></>,
    optimization: <><path d="M4 19V5M4 19h16" /><path d="m7 15 3-4 3 2 5-7" /><circle cx="7" cy="15" r=".8" /><circle cx="10" cy="11" r=".8" /><circle cx="13" cy="13" r=".8" /><circle cx="18" cy="6" r=".8" /></>,
    accounts: <><circle cx="9" cy="8" r="3" /><path d="M3 20v-1a6 6 0 0 1 12 0v1M16 5.5a3 3 0 0 1 0 5.8M18 14a5 5 0 0 1 3 4.6V20" /></>,
    system: <><circle cx="12" cy="12" r="3" /><path d="m19.4 15 .1.1a1.7 1.7 0 0 1-2.4 2.4l-.1-.1a1.7 1.7 0 0 0-2.9 1.2v.2a1.7 1.7 0 0 1-3.4 0v-.2a1.7 1.7 0 0 0-2.9-1.2l-.1.1a1.7 1.7 0 0 1-2.4-2.4l.1-.1a1.7 1.7 0 0 0-1.2-2.9H4a1.7 1.7 0 0 1 0-3.4h.2a1.7 1.7 0 0 0 1.2-2.9l-.1-.1a1.7 1.7 0 0 1 2.4-2.4l.1.1a1.7 1.7 0 0 0 2.9-1.2V4a1.7 1.7 0 0 1 3.4 0v.2a1.7 1.7 0 0 0 2.9 1.2l.1-.1a1.7 1.7 0 0 1 2.4 2.4l-.1.1a1.7 1.7 0 0 0 1.2 2.9h.2a1.7 1.7 0 0 1 0 3.4h-.2a1.7 1.7 0 0 0-1.2.9Z" /></>,
    collapse: <path d="m14 18-6-6 6-6" />,
    menu: <path d="M4 6h16M4 12h16M4 18h16" />,
    logout: <><path d="M10 17l5-5-5-5M15 12H3" /><path d="M12 3h6a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-6" /></>,
  }

  return <svg aria-hidden="true" viewBox="0 0 24 24" className="size-5 shrink-0" {...shared} {...props}>{shapes[name]}</svg>
}

export function AppLayout() {
  const { logout, hasRole, user } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const backendReadiness = useBackendReadiness()
  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const sidebarRef = useRef<HTMLElement>(null)
  const wasMobileOpenRef = useRef(false)
  const mobileTriggerRef = useRef<HTMLButtonElement>(null)
  const mobileCloseRef = useRef<HTMLButtonElement>(null)

  function handleLogout() {
    setMobileOpen(false)
    logout()
    navigate('/login', { replace: true })
  }

  function closeMobileNavigation() {
    setMobileOpen(false)
  }

  useEffect(() => {
    if (!mobileOpen) {
      if (wasMobileOpenRef.current) {
        wasMobileOpenRef.current = false
        mobileTriggerRef.current?.focus()
      }
      return
    }
    wasMobileOpenRef.current = true
    mobileCloseRef.current?.focus()
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        closeMobileNavigation()
        return
      }
      if (event.key === 'Tab') {
        const focusable = sidebarRef.current?.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])',
        )
        if (!focusable?.length) return
        const first = focusable[0]
        const last = focusable[focusable.length - 1]
        if (event.shiftKey && (document.activeElement === first || !sidebarRef.current?.contains(document.activeElement))) {
          event.preventDefault()
          last.focus()
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault()
          first.focus()
        }
      }
    }
    const originalOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    window.addEventListener('keydown', handleKeyDown)
    return () => {
      window.removeEventListener('keydown', handleKeyDown)
      document.body.style.overflow = originalOverflow
    }
  }, [mobileOpen])

  const sidebarWidth = collapsed ? 'lg:w-[76px]' : 'lg:w-[256px]'
  const sidebarVisibility = mobileOpen ? 'flex' : 'hidden lg:flex'

  return (
    <div className="min-h-screen bg-port-bg text-port-primary lg:flex">
      {mobileOpen && (
        <button
          type="button"
          aria-label="Dismiss navigation backdrop"
          onClick={closeMobileNavigation}
          tabIndex={-1}
          className="fixed inset-0 z-40 bg-black/60 lg:hidden"
        />
      )}

      <aside
        ref={sidebarRef}
        id="primary-sidebar"
        className={`${sidebarVisibility} ${sidebarWidth} fixed inset-y-0 left-0 z-50 w-72 max-w-[calc(100vw-3rem)] flex-col border-r border-port-border bg-port-secondary transition-[width,transform] duration-200 lg:sticky lg:top-0 lg:h-screen lg:shrink-0 lg:translate-x-0`}
        aria-label="PortSync sidebar"
        role={mobileOpen ? 'dialog' : undefined}
        aria-modal={mobileOpen ? true : undefined}
        aria-labelledby={mobileOpen ? 'mobile-navigation-title' : undefined}
      >
        <div className={`flex h-[76px] shrink-0 border-b border-port-border ${collapsed ? 'flex-col items-center justify-center gap-1 px-1' : 'items-center justify-between px-5'}`}>
          <Link to="/" onClick={closeMobileNavigation} className="flex min-w-0 items-center gap-3 rounded-md focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-port-cyan" aria-label="PortSync home">
            <span className="grid size-9 shrink-0 place-items-center rounded-md bg-port-teal text-base font-extrabold text-port-bg">P</span>
            {!collapsed && <span className="min-w-0"><span className="block text-base font-bold tracking-[0.08em] text-white">PortSync</span><span className="mt-0.5 block truncate text-[10px] font-medium uppercase tracking-[0.16em] text-port-muted">Port operations</span></span>}
          </Link>
          <button
            type="button"
            onClick={() => setCollapsed((value) => !value)}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            aria-controls="primary-sidebar"
            aria-expanded={!collapsed}
            className={`hidden shrink-0 items-center justify-center rounded-md text-port-text-secondary transition-colors hover:bg-port-elevated hover:text-port-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan lg:inline-flex ${collapsed ? 'size-6' : 'size-8'}`}
          >
            <Icon name="collapse" className={`size-4 transition-transform ${collapsed ? 'rotate-180' : ''}`} />
          </button>
        </div>

        {mobileOpen && <div className="flex items-center justify-between px-3 pt-3 lg:hidden"><span id="mobile-navigation-title" className="px-2 text-xs font-semibold uppercase tracking-[0.16em] text-port-muted">Navigation</span><button ref={mobileCloseRef} type="button" aria-label="Close navigation menu" onClick={closeMobileNavigation} className="rounded-md p-2 text-port-text-secondary hover:bg-port-elevated hover:text-port-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan"><span aria-hidden="true" className="text-xl leading-none">×</span></button></div>}

        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-3 py-5">
          <p className={`mb-2 px-3 text-[10px] font-semibold uppercase tracking-[0.17em] text-port-muted ${collapsed ? 'lg:sr-only' : ''}`}>Operations</p>
          <nav aria-label="Primary navigation" className="space-y-1">
            {navigation.filter(({ to }) => (to !== '/optimization' || hasRole('PORT_OPERATOR')) && (!['/accounts', '/resources'].includes(to) || hasRole('ADMIN')) && (to !== '/resources' || !user?.evaluation_mvp)).map(({ to, label, icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                onClick={closeMobileNavigation}
                aria-label={label}
                title={collapsed ? label : undefined}
                className={({ isActive }) => `group relative flex min-h-11 items-center gap-3 rounded-md border-l-2 px-3 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan ${collapsed ? 'lg:justify-center lg:px-0' : ''} ${isActive ? 'border-port-teal bg-port-elevated text-port-primary before:absolute before:inset-y-2 before:left-0 before:w-0.5 before:rounded-full before:bg-port-teal' : 'border-transparent text-port-text-secondary hover:bg-port-panel hover:text-port-primary'}`}
              >
                <Icon name={icon} />
                <span className={collapsed ? 'lg:sr-only' : ''}>{label}</span>
              </NavLink>
            ))}
          </nav>

          <div className={`my-5 border-t border-port-border ${collapsed ? 'lg:mx-1' : ''}`} />
          <p className={`mb-2 px-3 text-[10px] font-semibold uppercase tracking-[0.17em] text-port-muted ${collapsed ? 'lg:sr-only' : ''}`}>Platform</p>
          <nav aria-label="Platform navigation">
            <NavLink
              to="/system"
              onClick={closeMobileNavigation}
              aria-label="System"
              title={collapsed ? 'System' : undefined}
              className={({ isActive }) => `group relative flex min-h-11 items-center gap-3 rounded-md border-l-2 px-3 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan ${collapsed ? 'lg:justify-center lg:px-0' : ''} ${isActive ? 'border-port-teal bg-port-elevated text-port-primary before:absolute before:inset-y-2 before:left-0 before:w-0.5 before:rounded-full before:bg-port-teal' : 'border-transparent text-port-text-secondary hover:bg-port-panel hover:text-port-primary'}`}
            >
              <Icon name="system" />
              <span className={collapsed ? 'lg:sr-only' : ''}>System</span>
            </NavLink>
          </nav>

          <div className="mt-auto border-t border-port-border pt-4">
            <button
              type="button"
              onClick={handleLogout}
              aria-label="Sign out"
              title={collapsed ? 'Sign out' : undefined}
              className={`flex min-h-11 w-full items-center gap-3 rounded-md px-3 text-sm font-medium text-port-text-secondary transition-colors hover:bg-port-panel hover:text-port-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan ${collapsed ? 'lg:justify-center lg:px-0' : ''}`}
            >
              <Icon name="logout" />
              <span className={collapsed ? 'lg:sr-only' : ''}>Sign out</span>
            </button>
          </div>
        </div>
      </aside>

        <div className="flex min-h-screen min-w-0 flex-1 flex-col" inert={mobileOpen}>
        <div className="sticky top-0 z-30 flex h-[60px] items-center gap-3 border-b border-port-border bg-port-bg/95 px-4 backdrop-blur lg:hidden">
          <button
            ref={mobileTriggerRef}
            type="button"
            aria-label="Open navigation menu"
            aria-controls="primary-sidebar"
            aria-expanded={mobileOpen}
            onClick={() => setMobileOpen(true)}
            className="inline-flex size-10 items-center justify-center rounded-md border border-port-border bg-port-panel text-port-primary hover:bg-port-elevated focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan"
          >
            <Icon name="menu" />
          </button>
          <Link to="/" className="flex items-center gap-2 rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan"><span className="grid size-7 place-items-center rounded bg-port-teal text-xs font-extrabold text-port-bg">P</span><span className="text-sm font-bold tracking-[0.08em] text-white">PortSync</span></Link>
        </div>
        <header className="border-b border-port-border bg-port-bg px-4 py-3 sm:px-6 lg:px-8">
          <div className="mx-auto flex w-full max-w-[1500px] min-w-0 flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <p className="text-[10px] font-semibold uppercase tracking-[0.17em] text-port-muted">Port operations</p>
              <p className="mt-1 truncate text-lg font-semibold tracking-tight text-port-primary" aria-label="Current page">
                {pageTitleForPath(location.pathname)}
              </p>
            </div>
            <div
              role="status"
              aria-live="polite"
              aria-label={`Backend API readiness: ${readinessLabel(backendReadiness.connection)}`}
              className="inline-flex w-fit max-w-full items-center gap-2 rounded-md border border-port-border bg-port-secondary px-3 py-2 text-xs font-medium text-port-text-secondary"
            >
              <span aria-hidden="true" className={`size-2 shrink-0 rounded-full ${readinessColor(backendReadiness.connection)}`} />
              <span className="hidden sm:inline">Backend API</span>
              <span className="text-port-primary">{readinessLabel(backendReadiness.connection)}</span>
            </div>
          </div>
        </header>
        <main className="mx-auto min-h-[60vh] w-full max-w-[1500px] min-w-0 flex-1 px-4 py-5 sm:px-6 sm:py-6 lg:px-8 lg:py-8">
          <div className="min-w-0 rounded-lg border border-port-border bg-port-panel p-4 sm:p-6 lg:p-8">
            {user?.evaluation_mvp && <p className="mb-4 rounded-md border border-port-border px-3 py-2 text-sm text-port-text-secondary">
              Academic evaluation · Synthetic records · Proposal only
            </p>}
            <Outlet context={backendReadiness} />
          </div>
          <footer className="py-4 text-center text-xs text-port-muted">
            PortSync · Operational records
          </footer>
        </main>
      </div>
    </div>
  )
}
