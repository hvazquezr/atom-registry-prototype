import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, refName, type AtomInput, type CaseType } from '../api'
import { useAuth } from '../auth'
import AtomPicker from '../components/AtomPicker'
import ErrorBox, { fieldErrorMap } from '../components/ErrorBox'
import { formatDate } from '../hooks'

interface Item {
  atom_id: string
  key: string
  name: string
  type: string
  status: string
  calculated: boolean
  required: boolean
}

interface Draft {
  name: string
  key: string
  description: string
  id_prefix: string
  atoms: Item[]
}

const prefixOf = (key: string) => key.toUpperCase().replace(/[^A-Z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40)

function fromType(t: CaseType): Draft {
  return {
    name: t.name, key: t.key, description: t.description, id_prefix: t.id_prefix,
    atoms: t.atoms.map((a) => ({ atom_id: a.atom_id, key: a.key, name: a.name, type: a.type, status: a.status, calculated: a.calculated, required: a.required })),
  }
}

// Keyed by the case type so local edits reset when another one is opened.
export default function CaseTypeEdit() {
  const { key = 'new' } = useParams()
  return <CaseTypePage key={key} typeKey={key === 'new' ? null : key} />
}

function CaseTypePage({ typeKey }: { typeKey: string | null }) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const { can } = useAuth()
  const editable = can('cases:write')
  const ct = useQuery({
    queryKey: ['case-type', typeKey],
    queryFn: () => api<CaseType>(`/api/v1/case-types/${typeKey}`),
    enabled: !!typeKey,
  })
  const [draft, setDraft] = useState<Draft | null>(typeKey ? null : { name: '', key: '', description: '', id_prefix: '', atoms: [] })
  const [keyTouched, setKeyTouched] = useState(false)
  const [prefixTouched, setPrefixTouched] = useState(false)
  const d = draft ?? (ct.data ? fromType(ct.data) : null)
  const edit = (patch: Partial<Draft>) => d && setDraft({ ...d, ...patch })

  const pick = useMutation({
    mutationFn: (atomId: string) => api<AtomInput>(`/api/v1/atoms/${atomId}/input`),
    onSuccess: (a) => d && edit({ atoms: [...d.atoms, { atom_id: a.atom_id, key: a.key, name: a.name, type: a.type, status: a.status, calculated: a.calculated, required: false }] }),
  })
  const done = (t: CaseType) => {
    qc.setQueryData(['case-type', t.key], t)
    qc.invalidateQueries({ queryKey: ['case-types'] })
    setDraft(null)
    if (t.key !== typeKey) navigate(`/case-types/${t.key}`, { replace: true })
  }
  const save = useMutation({
    mutationFn: (x: Draft) => {
      const body = {
        name: x.name, description: x.description, id_prefix: x.id_prefix || undefined, key: x.key || undefined,
        atoms: x.atoms.map((a) => ({ atom: a.atom_id, required: a.required })),
      }
      return typeKey
        ? api<CaseType>(`/api/v1/case-types/${typeKey}`, { method: 'PATCH', body })
        : api<CaseType>('/api/v1/case-types', { body })
    },
    onSuccess: done,
  })
  const setStatus = useMutation({
    mutationFn: (status: string) => api<CaseType>(`/api/v1/case-types/${typeKey}`, { method: 'PATCH', body: { status } }),
    onSuccess: done,
  })
  const remove = useMutation({
    mutationFn: () => api(`/api/v1/case-types/${typeKey}`, { method: 'DELETE' }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['case-types'] })
      navigate('/case-types')
    },
  })

  const errors = fieldErrorMap(save.error)
  const t = ct.data
  if (!d) return <div><ErrorBox error={ct.error} />{ct.isLoading && <div className="muted">Loading…</div>}</div>

  const move = (i: number, by: number) => {
    const atoms = [...d.atoms]
    const [a] = atoms.splice(i, 1)
    atoms.splice(i + by, 0, a)
    edit({ atoms })
  }
  const setName = (name: string) => {
    const key = keyTouched || typeKey ? d.key : refName(name)
    edit({ name, key, id_prefix: prefixTouched || typeKey ? d.id_prefix : prefixOf(key) })
  }

  return (
    <div>
      <div className="page-head">
        <div>
          <div className="muted small"><Link to="/case-types">Case types</Link></div>
          <h1>
            {typeKey ? t?.name : 'New case type'}
            {t?.status === 'retired' && <span className="pill gray">retired</span>}
          </h1>
          {t && (
            <div className="muted small">
              {t.case_count} {t.case_count === 1 ? 'case' : 'cases'} · created {formatDate(t.created_at)}{t.created_by_name ? ` by ${t.created_by_name}` : ''} ·
              updated {formatDate(t.updated_at)}{t.updated_by_name ? ` by ${t.updated_by_name}` : ''}
            </div>
          )}
        </div>
        {t && editable && t.status === 'active' && (
          <Link to={`/cases/new?type=${t.key}`} className="button primary">New case of this type</Link>
        )}
      </div>
      <div className="two-col">
        <div>
          <div className="card">
            <div className={`form-field ${errors.name ? 'has-error' : ''}`}>
              <label>Name <span className="req">*</span></label>
              <input value={d.name} disabled={!editable} onChange={(e) => setName(e.target.value)} placeholder="e.g. Patient intake" />
              {errors.name && <div className="field-error">{errors.name}</div>}
            </div>
            <div className="form-field">
              <label>Description</label>
              <textarea rows={2} value={d.description} disabled={!editable} onChange={(e) => edit({ description: e.target.value })} />
            </div>
            <div className="grid2">
              <div className={`form-field ${errors.key ? 'has-error' : ''}`}>
                <label>Key</label>
                <input className="mono" value={d.key} disabled={!editable}
                  onChange={(e) => (setKeyTouched(true), edit({ key: e.target.value, id_prefix: prefixTouched || typeKey ? d.id_prefix : prefixOf(e.target.value) }))} />
                <div className="muted small">Used in the API: /api/v1/case-types/{d.key || 'key'}</div>
                {errors.key && <div className="field-error">{errors.key}</div>}
              </div>
              <div className={`form-field ${errors.id_prefix ? 'has-error' : ''}`}>
                <label>Case id prefix</label>
                <input className="mono" value={d.id_prefix} disabled={!editable} onChange={(e) => (setPrefixTouched(true), edit({ id_prefix: e.target.value }))} />
                <div className="muted small">New cases get ids like {(d.id_prefix || 'PREFIX')}-0001</div>
                {errors.id_prefix && <div className="field-error">{errors.id_prefix}</div>}
              </div>
            </div>
          </div>

          <div className="card">
            <h3>Atoms</h3>
            <div className="muted small">A case of this type is entered against these atoms, in this order. Required atoms must have a value.</div>
            {errors.atoms && <div className="field-error">{errors.atoms}</div>}
            <table className="table compact">
              <thead><tr><th /><th>Atom</th><th>Takes</th><th>Required</th><th /></tr></thead>
              <tbody>
                {d.atoms.map((a, i) => (
                  <tr key={a.atom_id}>
                    <td className="nowrap">
                      {editable && (
                        <>
                          <button className="icon" disabled={i === 0} onClick={() => move(i, -1)} title="Move up">↑</button>
                          <button className="icon" disabled={i === d.atoms.length - 1} onClick={() => move(i, 1)} title="Move down">↓</button>
                        </>
                      )}
                    </td>
                    <td>
                      <Link to={`/atoms/${a.atom_id}`}>{a.name}</Link>
                      {a.status !== 'active' && <span className="pill warn">{a.status}</span>}
                      <div className="muted small mono">@{a.key}</div>
                      {errors[`atoms[${i}]`] && <div className="field-error">{errors[`atoms[${i}]`]}</div>}
                    </td>
                    <td className="muted small">{a.calculated ? <span className="pill blue">calculated</span> : a.type}</td>
                    <td>
                      {a.calculated ? <span className="muted small">—</span> : (
                        <input type="checkbox" checked={a.required} disabled={!editable}
                          onChange={(e) => edit({ atoms: d.atoms.map((x) => x.atom_id === a.atom_id ? { ...x, required: e.target.checked } : x) })} />
                      )}
                    </td>
                    <td>
                      {editable && <button className="link danger small" onClick={() => edit({ atoms: d.atoms.filter((x) => x.atom_id !== a.atom_id) })}>Remove</button>}
                    </td>
                  </tr>
                ))}
                {d.atoms.length === 0 && <tr><td colSpan={5} className="muted">No atoms yet. Add some below.</td></tr>}
              </tbody>
            </table>
            {editable && (
              <div className="form-field">
                <label>Add an atom</label>
                <AtomPicker exclude={d.atoms.map((a) => a.atom_id)} onPick={(a) => pick.mutate(a.id)} />
              </div>
            )}
          </div>

          {editable && (
            <>
              <ErrorBox error={save.error ?? pick.error ?? setStatus.error ?? remove.error} />
              <div className="actions">
                <button className="primary" disabled={save.isPending || (!!typeKey && !draft)} onClick={() => save.mutate(d)}>
                  {typeKey ? 'Save changes' : 'Create case type'}
                </button>
                {draft && typeKey && <button onClick={() => (setDraft(null), save.reset())}>Discard changes</button>}
                {t && t.status === 'active' && <button onClick={() => setStatus.mutate('retired')}>Retire</button>}
                {t && t.status === 'retired' && <button onClick={() => setStatus.mutate('active')}>Reactivate</button>}
                {t && t.case_count === 0 && <button className="danger" onClick={() => remove.mutate()}>Delete</button>}
              </div>
            </>
          )}
        </div>
        <div className="side">
          <div className="card">
            <h3>API</h3>
            {typeKey && <><div className="muted small">This case type:</div><pre className="json">GET /api/v1/case-types/{typeKey}</pre></>}
            <div className="muted small">Start a case of it:</div>
            <pre className="json">{`POST /api/v1/cases
{"case_type": "${d.key || 'key'}",
 "values": {${d.atoms.filter((a) => !a.calculated).slice(0, 2).map((a) => `"${a.key}": …`).join(', ')}}}`}</pre>
            {t && t.case_count > 0 && <Link to={`/cases?case_type=${t.key}`}>See its {t.case_count} {t.case_count === 1 ? 'case' : 'cases'}</Link>}
          </div>
          <div className="card inset">
            <div className="muted small">
              Retiring a case type keeps its cases but starts no new ones. A case type can be deleted only while no case uses it.
              Taking an atom out keeps the values already entered in cases.
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
