import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router';

import { apiPost } from '../api/client';
import type { InvitationPreview } from '../api/types';
import { useAuth } from '../auth/AuthContext';
import { Button, errorText, Notice } from '../components/ui';
import { RegisterPage } from './RegisterPage';

/** Invitation links carry the token in the URL fragment (never sent to servers or logs). */
export function InvitePage() {
  const { hash } = useLocation();
  const token = new URLSearchParams(hash.replace(/^#/, '')).get('token') ?? '';
  const { status, user, api, reloadUser } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);

  const preview = useQuery({
    queryKey: ['invitation', token],
    queryFn: () => apiPost<InvitationPreview>('/invitations/preview', { token }),
    enabled: token.length > 10,
    retry: false,
  });

  if (!token) return <Notice tone="error">This invitation link is incomplete.</Notice>;
  if (preview.isPending) return <p>Checking invitation…</p>;
  if (preview.isError) return <Notice tone="error">{errorText(preview.error)}</Notice>;
  const inv = preview.data;
  if (inv.accepted || inv.expired) {
    return (
      <Notice tone="warning">
        This invitation has {inv.accepted ? 'already been used' : 'expired'}. Ask the organisation
        owner for a new one.
      </Notice>
    );
  }

  const heading = (
    <div className="mx-auto mb-6 max-w-sm">
      <h1 className="text-2xl font-bold">Join {inv.organisation_name}</h1>
      <p className="text-sm text-slate-600 dark:text-slate-300">
        Invitation for <strong>{inv.email}</strong> as <strong>{inv.role}</strong>.
      </p>
    </div>
  );

  if (status === 'authenticated' && user) {
    const accept = async () => {
      try {
        const org = await api.post<{ id: string }>('/invitations/accept', { token });
        await reloadUser();
        navigate(`/app/${org.id}/devices`);
      } catch (e) {
        setError(errorText(e));
      }
    };
    return (
      <div>
        {heading}
        <div className="mx-auto max-w-sm space-y-3">
          {error && <Notice tone="error">{error}</Notice>}
          {user.email !== inv.email && (
            <Notice tone="warning">
              You are signed in as {user.email}. Sign in as {inv.email} to accept.
            </Notice>
          )}
          <Button variant="primary" onClick={accept} disabled={user.email !== inv.email}>
            Accept invitation
          </Button>
        </div>
      </div>
    );
  }
  return (
    <div>
      {heading}
      <RegisterPage invitationToken={token} invitedEmail={inv.email} />
      <p className="mx-auto mt-4 max-w-sm text-sm">
        Already have an account?{' '}
        <Link to={`/login?next=${encodeURIComponent(`/invite${hash}`)}`} className="underline">
          Sign in
        </Link>{' '}
        and open this link again.
      </p>
    </div>
  );
}
