import { useState, type FormEvent } from 'react';
import { Link, Navigate, useNavigate } from 'react-router';

import { useAuth } from '../auth/AuthContext';
import { Button, errorText, Field, inputClass, Notice } from '../components/ui';

export function RegisterPage({
  invitationToken,
  invitedEmail,
}: {
  invitationToken?: string;
  invitedEmail?: string;
}) {
  const { register, status } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({
    name: '',
    email: invitedEmail ?? '',
    password: '',
    organisation_name: '',
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (status === 'authenticated' && !invitationToken) return <Navigate to="/app" replace />;

  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await register({
        name: form.name,
        email: form.email,
        password: form.password,
        ...(invitationToken
          ? { invitation_token: invitationToken }
          : { organisation_name: form.organisation_name || undefined }),
      });
      navigate('/app', { replace: true });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-sm">
      <h1 className="mb-4 text-2xl font-bold">Create an account</h1>
      <form onSubmit={submit} className="space-y-3" aria-label="Create an account">
        {error && <Notice tone="error">{error}</Notice>}
        <Field label="Your name">
          <input
            required
            className={inputClass}
            value={form.name}
            onChange={set('name')}
            autoComplete="name"
          />
        </Field>
        <Field label="Email">
          <input
            type="email"
            required
            autoComplete="email"
            readOnly={Boolean(invitedEmail)}
            className={inputClass}
            value={form.email}
            onChange={set('email')}
          />
        </Field>
        <Field label="Password" hint="At least 10 characters.">
          <input
            type="password"
            required
            minLength={10}
            autoComplete="new-password"
            className={inputClass}
            value={form.password}
            onChange={set('password')}
          />
        </Field>
        {!invitationToken && (
          <Field label="Organisation name" hint="You become its owner. Optional.">
            <input
              className={inputClass}
              value={form.organisation_name}
              onChange={set('organisation_name')}
            />
          </Field>
        )}
        <Button type="submit" variant="primary" className="w-full" disabled={busy}>
          {busy ? 'Creating…' : 'Create account'}
        </Button>
      </form>
      {!invitationToken && (
        <p className="mt-4 text-sm">
          Already registered?{' '}
          <Link to="/login" className="underline">
            Sign in
          </Link>
          .
        </p>
      )}
    </div>
  );
}
