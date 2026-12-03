import { NavLink, Navigate, Outlet, useLocation, useNavigate, useParams } from 'react-router';

import type { Membership } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';

/** Signed-in area. /app goes to the first organisation; /app/:orgId/* is org-scoped. */
export function RequireAuth() {
  const { status } = useAuth();
  const location = useLocation();
  if (status === 'loading') return <p>Loading…</p>;
  if (status === 'anonymous') {
    const next = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/login?next=${next}`} replace />;
  }
  return <Outlet />;
}

export function FirstOrgRedirect() {
  const { user } = useAuth();
  const first = user?.memberships[0];
  if (!first) return <p>You are not a member of any organisation yet.</p>;
  return <Navigate to={`/app/${first.organisation_id}`} replace />;
}

// eslint-disable-next-line react-refresh/only-export-components
export function useOrg(): Membership {
  const { orgId } = useParams();
  const { user } = useAuth();
  const m = user?.memberships.find((x) => x.organisation_id === orgId);
  if (!m) throw new Response('Not found', { status: 404 });
  return m;
}

const tab = ({ isActive }: { isActive: boolean }) =>
  `border-b-2 px-3 py-2 text-sm font-medium ${
    isActive
      ? 'border-sky-700 text-slate-900 dark:border-sky-400 dark:text-white'
      : 'border-transparent text-slate-600 hover:text-slate-900 dark:text-slate-300'
  }`;

export function FleetLayout() {
  const { orgId } = useParams();
  const { user } = useAuth();
  const navigate = useNavigate();
  const m = user?.memberships.find((x) => x.organisation_id === orgId);
  if (!user || !m) return <p>Organisation not found, or you are not a member.</p>;
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <label className="text-sm">
          <span className="sr-only">Organisation</span>
          <select
            className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-lg font-semibold dark:border-slate-600 dark:bg-slate-900"
            value={m.organisation_id}
            onChange={(e) => navigate(`/app/${e.target.value}`)}
          >
            {user.memberships.map((x) => (
              <option key={x.organisation_id} value={x.organisation_id}>
                {x.organisation_name}
              </option>
            ))}
          </select>
        </label>
        <span className="rounded bg-slate-100 px-2 py-0.5 text-xs dark:bg-slate-800">
          your role: {m.role}
        </span>
      </div>
      <nav
        aria-label="Organisation"
        className="mb-6 flex gap-1 border-b border-slate-200 dark:border-slate-700"
      >
        <NavLink end to={`/app/${orgId}`} className={tab}>
          Dashboard
        </NavLink>
        <NavLink to={`/app/${orgId}/devices`} className={tab}>
          Devices
        </NavLink>
        <NavLink to={`/app/${orgId}/alerts`} className={tab}>
          Alerts
        </NavLink>
        <NavLink to={`/app/${orgId}/members`} className={tab}>
          Members
        </NavLink>
      </nav>
      <Outlet />
    </div>
  );
}
