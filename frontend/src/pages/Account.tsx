import { useMutation } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { api } from '../api'
import ErrorBox from '../components/ErrorBox'

const EMPTY = { current: '', next: '', repeat: '' }

export default function Account() {
  const [form, setForm] = useState(EMPTY)
  const change = useMutation({
    mutationFn: () => api('/internal/auth/password', { body: { current_password: form.current, new_password: form.next } }),
    onSuccess: () => setForm(EMPTY),
  })
  const mismatch = form.repeat !== '' && form.repeat !== form.next
  const submit = (e: FormEvent) => {
    e.preventDefault()
    change.mutate()
  }

  return (
    <div>
      <div className="page-head"><h1>Change password</h1></div>
      <form className="card" onSubmit={submit}>
        <div className="form-field">
          <label htmlFor="current">Current password</label>
          <input id="current" type="password" autoComplete="current-password" value={form.current} onChange={(e) => setForm({ ...form, current: e.target.value })} />
        </div>
        <div className="form-field">
          <label htmlFor="next">New password (12+ characters)</label>
          <input id="next" type="password" autoComplete="new-password" value={form.next} onChange={(e) => setForm({ ...form, next: e.target.value })} />
        </div>
        <div className="form-field">
          <label htmlFor="repeat">New password again</label>
          <input id="repeat" type="password" autoComplete="new-password" value={form.repeat} onChange={(e) => setForm({ ...form, repeat: e.target.value })} />
          {mismatch && <div className="small muted">The two new passwords don't match.</div>}
        </div>
        <ErrorBox error={change.error} />
        {change.isSuccess && <p className="small">Password changed. You're signed out everywhere else.</p>}
        <button className="primary" disabled={!form.current || form.next.length < 12 || form.next !== form.repeat || change.isPending}>Change password</button>
      </form>
    </div>
  )
}
