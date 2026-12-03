import { NavLink, Outlet, Route, Routes, useNavigate } from 'react-router';

import { useAuth } from './auth/AuthContext';
import { AlertsPage } from './features/fleet/AlertsPage';
import { DashboardPage } from './features/fleet/DashboardPage';
import { DeviceDetailPage } from './features/fleet/DeviceDetailPage';
import { DevicesPage } from './features/fleet/DevicesPage';
import { FirstOrgRedirect, FleetLayout, RequireAuth } from './features/fleet/FleetLayout';
import { MembersPage } from './features/fleet/MembersPage';
import { ThemeToggle } from './lib/theme';
import { InvitePage } from './pages/InvitePage';
import { LoginPage } from './pages/LoginPage';
import { PayloadPage } from './pages/PayloadPage';
import { PlannerPage } from './pages/PlannerPage';
import { RegisterPage } from './pages/RegisterPage';
import { SystemStatusPage } from './pages/SystemStatusPage';

const navClass = ({ isActive }: { isActive: boolean }) =>
  `rounded-md px-2 py-1 text-sm font-medium ${
    isActive
      ? 'bg-slate-200 text-slate-900 dark:bg-slate-800 dark:text-white'
      : 'text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white'
  }`;

function AccountNav() {
  const { status, user, logout } = useAuth();
  const navigate = useNavigate();
  if (status === 'loading') return null;
  if (status === 'anonymous')
    return (
      <NavLink to="/login" className={navClass}>
        Sign in
      </NavLink>
    );
  return (
    <span className="flex items-center gap-2 text-sm">
      <span className="hidden text-slate-600 sm:inline dark:text-slate-300">{user?.name}</span>
      <button
        type="button"
        className="rounded-md px-2 py-1 font-medium text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white"
        onClick={() => void logout().then(() => navigate('/'))}
      >
        Sign out
      </button>
    </span>
  );
}

function Layout() {
  return (
    <div className="min-h-screen bg-white text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:rounded focus:bg-white focus:p-2 focus:text-slate-900"
      >
        Skip to content
      </a>
      <header className="border-b border-slate-200 dark:border-slate-800">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
          <span className="text-lg font-bold">NTN IoT Planner</span>
          <nav aria-label="Main" className="flex flex-wrap gap-1">
            <NavLink to="/" end className={navClass}>
              Planner
            </NavLink>
            <NavLink to="/payload" className={navClass}>
              Payload designer
            </NavLink>
            <NavLink to="/app" className={navClass}>
              Fleet
            </NavLink>
            <NavLink to="/status" className={navClass}>
              Status
            </NavLink>
            <a href="/docs" className={navClass({ isActive: false })}>
              API docs
            </a>
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <AccountNav />
            <ThemeToggle />
          </div>
        </div>
      </header>
      <main id="main" className="mx-auto max-w-7xl px-4 py-6">
        <Outlet />
      </main>
    </div>
  );
}

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<PlannerPage />} />
        <Route path="payload" element={<PayloadPage />} />
        <Route path="status" element={<SystemStatusPage />} />
        <Route path="login" element={<LoginPage />} />
        <Route path="register" element={<RegisterPage />} />
        <Route path="invite" element={<InvitePage />} />
        <Route path="app" element={<RequireAuth />}>
          <Route index element={<FirstOrgRedirect />} />
          <Route path=":orgId" element={<FleetLayout />}>
            <Route index element={<DashboardPage />} />
            <Route path="devices" element={<DevicesPage />} />
            <Route path="devices/:deviceId" element={<DeviceDetailPage />} />
            <Route path="alerts" element={<AlertsPage />} />
            <Route path="members" element={<MembersPage />} />
          </Route>
        </Route>
        <Route path="*" element={<p>Page not found.</p>} />
      </Route>
    </Routes>
  );
}
