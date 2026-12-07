import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ApiError, api, type AtomInput, type AtomInputSpec, type Case, type CaseChange, type Field, type Values } from '../api'
import { useAuth } from '../auth'
import AtomPicker from '../components/AtomPicker'
import ErrorBox, { fieldErrorMap } from '../components/ErrorBox'
import FieldInput from '../components/FieldInput'
import { formatDate, showValue } from '../hooks'

/** One atom on the case page: what it is and the kind of value it takes. */
interface Row {
  atom_id: string
  key: string
  name: string
  description: string
  input: AtomInputSpec
  calculated: boolean
  status: string
}

function asField(row: Row): Field {
  return {
    key: row.key, label: row.name, description: row.description,
    type: row.input.type === 'boolean' ? 'options' : row.input.type,
    required: false, config: row.input.config, calculated: false, expression: null, depends_on: [], time_dependent: false, position: 0,
  }
}

function BooleanInput({ row, value, error, onChange }: { row: Row; value: unknown; error?: string; onChange: (v: unknown) => void }) {
  return (
    <div className={`form-field ${error ? 'has-error' : ''}`}>
      <label>{row.name}</label>
      {row.description && <div className="muted small">{row.description}</div>}
      <div className="row">
        {[true, false].map((v) => (
          <label key={String(v)} className="check">
            <input type="radio" name={row.key} checked={value === v} onChange={() => onChange(v)} /> {v ? 'Yes' : 'No'}
          </label>
        ))}
      </div>
      {error && <div className="field-error">{error}</div>}
    </div>
  )
}

function History({ caseId }: { caseId: string }) {
  const changes = useQuery({
    queryKey: ['case-history', caseId],
    queryFn: () => api<CaseChange[]>(`/api/v1/cases/${encodeURIComponent(caseId)}/history`),
  })
  return (
    <div className="card">
      <h3>History</h3>
      <ErrorBox error={changes.error} />
      <ul className="plain">
        {changes.data?.map((c, i) => (
          <li key={i}>
            <strong>{c.atom_name ?? c.key}</strong>: {c.cleared ? <span className="muted">cleared</span> : showValue(c.value)}
            <div className="muted small">{c.changed_by_name} · {formatDate(c.changed_at)} · revision {c.revision}</div>
          </li>
        ))}
        {changes.data?.length === 0 && <li className="muted small">No changes yet.</li>}
      </ul>
    </div>
  )
}

// Keyed by case id so local edits reset when another case is opened.
export default function CaseEdit() {
  const { caseId = '' } = useParams()
  return <CasePage key={caseId} caseId={caseId} />
}

function CasePage({ caseId }: { caseId: string }) {
  const qc = useQueryClient()
  const { can } = useAuth()
  const path = `/api/v1/cases/${encodeURIComponent(caseId)}/atoms`
  const kase = useQuery({
    queryKey: ['case', caseId],
    queryFn: async () => {
      try {
        return await api<Case>(path)
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null
        throw e
      }
    },
  })
  const [added, setAdded] = useState<Row[]>([])
  const [edits, setEdits] = useState<Values>({})
  const [removed, setRemoved] = useState<Set<string>>(new Set())
  const pick = useMutation({
    mutationFn: (atomId: string) => api<AtomInput>(`/api/v1/atoms/${atomId}/input`),
    onSuccess: (a) => setAdded((rows) => [...rows, { ...a, atom_id: a.atom_id }]),
  })
  const save = useMutation({
    mutationFn: (values: Values) => api<Case>(path, { body: { values } }),
    onSuccess: (c) => {
      qc.setQueryData(['case', caseId], c.deleted ? null : c)
      qc.invalidateQueries({ queryKey: ['cases'] })
      qc.invalidateQueries({ queryKey: ['case-history', caseId] })
      setAdded([])
      setEdits({})
      setRemoved(new Set())
    },
  })

  const c = kase.data
  const savedRows: Row[] = (c?.atoms ?? []).map((a) => ({
    atom_id: a.atom.id, key: a.key, name: a.atom.name, description: String(a.atom.values.description ?? ''),
    input: a.input, calculated: a.calculated, status: a.atom.status,
  }))
  const saved = new Map((c?.atoms ?? []).map((a) => [a.atom.id, a.value]))
  const rows = [...savedRows, ...added.filter((r) => !saved.has(r.atom_id))].filter((r) => !removed.has(r.atom_id))
  const editable = can('cases:write')
  const errors = fieldErrorMap(save.error)
  const valueOf = (r: Row) => (r.atom_id in edits ? edits[r.atom_id] : saved.get(r.atom_id))

  const diff: Values = {}
  for (const [id, v] of Object.entries(edits)) {
    if (JSON.stringify(v) !== JSON.stringify(saved.get(id) ?? null)) diff[id] = v
  }
  for (const id of removed) if (saved.has(id)) diff[id] = null
  const dirty = Object.keys(diff).length > 0

  return (
    <div>
      <div className="page-head">
        <div>
          <div className="muted small"><Link to="/cases">Cases</Link></div>
          <h1 className="mono">{caseId}</h1>
          {c ? (
            <div className="muted small">
              {c.atoms.length} {c.atoms.length === 1 ? 'atom' : 'atoms'} · started {formatDate(c.created_at)}{c.created_by_name ? ` by ${c.created_by_name}` : ''} · updated{' '}
              {formatDate(c.updated_at)}{c.updated_by_name ? ` by ${c.updated_by_name}` : ''}
            </div>
          ) : kase.isSuccess && <div className="muted small">New case: add atoms and save to start it.</div>}
        </div>
      </div>
      <ErrorBox error={kase.error} />
      <div className="two-col">
        <div>
          <div className="card preview">
            {rows.length === 0 && kase.isSuccess && <div className="muted">This case has no atoms yet.</div>}
            {rows.map((r) => {
              const key = r.key
              const err = errors[key] ?? errors[r.atom_id]
              return (
                <div key={r.atom_id} className={`preview-item case-atom ${r.calculated ? 'calculated' : ''}`}>
                  <div className="row spread">
                    <Link to={`/atoms/${r.atom_id}`} className="muted small mono">@{key}</Link>
                    {editable && !r.calculated && (
                      <button className="link small" onClick={() => setRemoved(new Set([...removed, r.atom_id]))}>Remove</button>
                    )}
                  </div>
                  {r.calculated ? (
                    <div className="form-field">
                      <label>{r.name} <span className="pill blue">calculated</span></label>
                      <div className="calc-value">
                        {valueOf(r) === undefined || valueOf(r) === null
                          ? <span className="muted">Worked out from its formula once every atom it uses has a value in this case</span>
                          : showValue(valueOf(r))}
                      </div>
                    </div>
                  ) : !editable ? (
                    <div className="form-field">
                      <label>{r.name}</label>
                      <div className="calc-value">{showValue(valueOf(r)) || <span className="muted">No value</span>}</div>
                    </div>
                  ) : r.input.type === 'boolean' ? (
                    <BooleanInput row={r} value={valueOf(r)} error={err} onChange={(v) => setEdits({ ...edits, [r.atom_id]: v })} />
                  ) : (
                    <FieldInput field={asField(r)} value={valueOf(r)} error={err} onChange={(v) => setEdits({ ...edits, [r.atom_id]: v })} />
                  )}
                </div>
              )
            })}
            {c?.errors.map((e) => <div key={e.atom_id} className="field-error">{e.key}: {e.message}</div>)}
            {editable && (
              <>
                <div className="form-field">
                  <label>Add an atom to this case</label>
                  <AtomPicker exclude={rows.map((r) => r.atom_id)} onPick={(a) => pick.mutate(a.id)} />
                </div>
                <ErrorBox error={save.error ?? pick.error} />
                <div className="actions">
                  <button className="primary" disabled={!dirty || save.isPending} onClick={() => save.mutate(diff)}>
                    {c ? 'Save changes' : 'Save case'}
                  </button>
                  {(dirty || added.length > 0) && (
                    <button onClick={() => (setEdits({}), setAdded([]), setRemoved(new Set()))}>Discard changes</button>
                  )}
                </div>
              </>
            )}
          </div>
        </div>
        <div className="side">
          <div className="card">
            <h3>API</h3>
            <div className="muted small">Every atom in this case:</div>
            <pre className="json">GET {path}</pre>
          </div>
          {c && <History caseId={caseId} />}
        </div>
      </div>
    </div>
  )
}
