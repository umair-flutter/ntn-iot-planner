import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';

import type { InvitationCreated, Role } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { Button, Card, errorText, Field, inputClass, Notice } from '../../components/ui';
import { formatDateTime } from '../../lib/format';
import { useOrg } from './FleetLayout';
import { useInvitations, useMembers } from './queries';

const ROLES: Role[] = ['owner', 'engineer', 'viewer'];
const ROLE_HELP: Record<Role, string> = {
  owner: 'everything, including members',
  engineer: 'devices, schemas and alerts',
  viewer: 'read only',
};

export function MembersPage() {
  const org = useOrg();
  const { api, user, reloadUser } = useAuth();
  const qc = useQueryClient();
  const isOwner = org.role === 'owner';
  const members = useMembers(org.organisation_id);
  const invitations = useInvitations(org.organisation_id, isOwner);
  const base = `/orgs/${org.organisation_id}`;
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<Role>('viewer');
  const [created, setCreated] = useState<InvitationCreated | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ['org', org.organisation_id] });

  const invite = useMutation({
    mutationFn: () => api.post<InvitationCreated>(`${base}/invitations`, { email, role }),
    onSuccess: (inv) => {
      setCreated(inv);
      setEmail('');
      void refresh();
    },
  });
  const changeRole = useMutation({
    mutationFn: (v: { userId: string; role: Role }) =>
      api.patch(`${base}/members/${v.userId}`, { role: v.role }),
    onSuccess: () => void Promise.all([refresh(), reloadUser()]),
  });
  const removeMember = useMutation({
    mutationFn: (userId: string) => api.del(`${base}/members/${userId}`),
    onSuccess: () => void Promise.all([refresh(), reloadUser()]),
  });
  const revoke = useMutation({
    mutationFn: (id: string) => api.del(`${base}/invitations/${id}`),
    onSuccess: () => void refresh(),
  });
  const err = invite.error ?? changeRole.error ?? removeMember.error ?? revoke.error;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    invite.mutate();
  };

  return (
    <div className="space-y-4">
      {err && <Notice tone="error">{errorText(err)}</Notice>}
      <Card title="Members">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">Members and roles</caption>
          <thead className="text-slate-600 dark:text-slate-300">
            <tr>
              <th scope="col" className="pb-2 font-medium">
                Name
              </th>
              <th scope="col" className="pb-2 font-medium">
                Email
              </th>
              <th scope="col" className="pb-2 font-medium">
                Role
              </th>
              <th scope="col" className="pb-2">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {members.data?.map((m) => (
              <tr key={m.user_id} className="border-t border-slate-100 dark:border-slate-800">
                <td className="py-2">
                  {m.name}
                  {m.user_id === user?.id && ' (you)'}
                </td>
                <td className="py-2">{m.email}</td>
                <td className="py-2">
                  {isOwner ? (
                    <select
                      aria-label={`Role of ${m.name}`}
                      className="rounded border border-slate-300 bg-white px-1 py-0.5 dark:border-slate-600 dark:bg-slate-900"
                      value={m.role}
                      onChange={(e) =>
                        changeRole.mutate({ userId: m.user_id, role: e.target.value as Role })
                      }
                    >
                      {ROLES.map((r) => (
                        <option key={r}>{r}</option>
                      ))}
                    </select>
                  ) : (
                    m.role
                  )}
                </td>
                <td className="py-2 text-right">
                  {(isOwner || m.user_id === user?.id) && (
                    <Button
                      variant="danger"
                      onClick={() =>
                        window.confirm(
                          m.user_id === user?.id ? 'Leave this organisation?' : `Remove ${m.name}?`,
                        ) && removeMember.mutate(m.user_id)
                      }
                    >
                      {m.user_id === user?.id ? 'Leave' : 'Remove'}
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      {isOwner && (
        <Card title="Invite someone">
          {created && (
            <div className="mb-3">
              <Notice tone="success">
                Invitation for {created.email} created.{' '}
                {created.email_sent
                  ? 'An email is on its way.'
                  : 'Email is not set up, so send them this link:'}
              </Notice>
              {!created.email_sent && (
                <code className="mt-2 block break-all rounded bg-slate-100 p-2 text-xs dark:bg-slate-800">
                  {created.accept_url}
                </code>
              )}
            </div>
          )}
          <form
            onSubmit={submit}
            className="grid gap-3 sm:grid-cols-[1fr_12rem_auto] sm:items-end"
            aria-label="Invite"
          >
            <Field label="Email">
              <input
                type="email"
                required
                className={inputClass}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </Field>
            <Field label="Role">
              <select
                className={inputClass}
                value={role}
                onChange={(e) => setRole(e.target.value as Role)}
              >
                {ROLES.map((r) => (
                  <option key={r} value={r}>
                    {r} – {ROLE_HELP[r]}
                  </option>
                ))}
              </select>
            </Field>
            <Button type="submit" variant="primary" disabled={invite.isPending}>
              Send invitation
            </Button>
          </form>
          {invitations.data && invitations.data.some((i) => !i.accepted_at) && (
            <ul className="mt-4 space-y-1 text-sm">
              {invitations.data
                .filter((i) => !i.accepted_at)
                .map((i) => (
                  <li key={i.id} className="flex flex-wrap items-center justify-between gap-2">
                    <span>
                      {i.email} as {i.role}, expires {formatDateTime(i.expires_at, 'local')}
                    </span>
                    <Button onClick={() => revoke.mutate(i.id)}>Revoke</Button>
                  </li>
                ))}
            </ul>
          )}
        </Card>
      )}
    </div>
  );
}
