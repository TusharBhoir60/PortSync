import { Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider } from './auth/AuthContext'
import { AppLayout } from './components/AppLayout'
import { ApiStatus } from './components/ApiStatus'
import { RequireAuth } from './components/RequireAuth'
import { LoginPage } from './pages/LoginPage'
import { ContainerDetailPage } from './pages/ContainerDetailPage'
import { ContainerListPage } from './pages/ContainerListPage'
import { JobDetailPage } from './pages/JobDetailPage'
import { JobListPage } from './pages/JobListPage'
import { DispatchDetailPage } from './pages/DispatchDetailPage'
import { DispatchListPage } from './pages/DispatchListPage'
import { YardDetailPage } from './pages/YardDetailPage'
import { YardListPage } from './pages/YardListPage'
import { VesselDetailPage } from './pages/VesselDetailPage'
import { VesselListPage } from './pages/VesselListPage'
import { VisitDetailPage } from './pages/VisitDetailPage'
import { VisitListPage } from './pages/VisitListPage'

function HomePage() {
  return (
    <section className="space-y-6">
      <div>
        <p className="text-sm font-semibold uppercase tracking-[0.2em] text-cyan-300">Project foundation</p>
        <h2 className="mt-3 text-3xl font-semibold tracking-tight text-white">Port operations, connected.</h2>
        <p className="mt-3 max-w-2xl text-slate-300">
          Vessel, visit, container, yard-slot, job, and dispatch records are available in read-only views. Planning, simulation, and the digital twin will be added in later milestones.
        </p>
      </div>
      <ApiStatus />
    </section>
  )
}

function SystemPage() {
  return (
    <section className="space-y-4">
      <p className="text-sm font-semibold uppercase tracking-[0.2em] text-cyan-300">System</p>
      <h2 className="text-3xl font-semibold text-white">Foundation services</h2>
      <p className="max-w-2xl text-slate-300">Live dependency state is read from the backend readiness endpoint.</p>
      <ApiStatus />
    </section>
  )
}

function NotFoundPage() {
  return <h2 className="text-2xl font-semibold text-white">Page not found</h2>
}

export default function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route element={<RequireAuth />}>
          <Route element={<AppLayout />}>
            <Route index element={<HomePage />} />
            <Route path="system" element={<SystemPage />} />
            <Route path="vessels" element={<VesselListPage />} />
            <Route path="vessels/:vesselId" element={<VesselDetailPage />} />
            <Route path="visits" element={<VisitListPage />} />
            <Route path="visits/:visitId" element={<VisitDetailPage />} />
            <Route path="containers" element={<ContainerListPage />} />
            <Route path="containers/:containerId" element={<ContainerDetailPage />} />
            <Route path="yard" element={<YardListPage />} />
            <Route path="yard/:slotId" element={<YardDetailPage />} />
            <Route path="jobs" element={<JobListPage />} />
            <Route path="jobs/:jobId" element={<JobDetailPage />} />
            <Route path="dispatches" element={<DispatchListPage />} />
            <Route path="dispatches/:dispatchId" element={<DispatchDetailPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AuthProvider>
  )
}
