import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, qs, type CaseSummary, type CaseType, type Page } from '../api'
import { useAuth } from '../auth'
import ErrorBox from '../components/ErrorBox'
import { formatDate } from '../hooks'

const PAGE_SIZE = 25

export default function CaseList() {
  const { can } = useAuth()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const page = Number(params.get('page') ?? 1)
  const [q, setQ] = useState(params.get('q') ?? '')
  const [newId, setNewId] = useState('')

  const query = { q: params.get('q'), case_type: params.get('case_type'), page, page_size: PAGE_SIZE }
  const types = useQuery({ queryKey: ['case-types', '', true], queryFn: () => api<CaseType[]>('/api/v1/case-types') })
  const cases = useQuery({
    queryKey: ['cases', query],
    queryFn: () => api<Page<CaseSummary>>(`/api/v1/cases${qs(query)}`),
    placeholderData: keepPreviousData,
  })
  const set = (k: string, v: string | null) => {
    const next = new URLSearchParams(params)
    if (v) next.set(k, v)
    else next.delete(k)
    if (k !== 'page') next.delete('page')
    setParams(next)
  }
  const pages = Math.max(1, Math.ceil((cases.data?.total ?? 0) / PAGE_SIZE))
  const validId = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$/.test(newId.trim())

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Cases</h1>
          <div className="muted small">
            A case holds atom values under a case id. Cases are entered against a <Link to="/case-types">case type</Link>,
            a named collection of atoms.
          </div>
        </div>
        {can('cases:write') && <Link to="/cases/new" className="button primary">New case</Link>}
      </div>
      <div className="toolbar">
        <form className="row grow" onSubmit={(e) => (e.preventDefault(), set('q', q))}>
          <input type="search" className="grow" placeholder="Search case ids…" value={q} onChange={(e) => setQ(e.target.value)} />
          <button>Search</button>
        </form>
        <select value={params.get('case_type') ?? ''} onChange={(e) => set('case_type', e.target.value || null)}>
          <option value="">All case types</option>
          {types.data?.map((t) => <option key={t.id} value={t.key}>{t.name}</option>)}
          <option value="none">No case type</option>
        </select>
        <form className="row" style={{ flexWrap: 'nowrap' }} onSubmit={(e) => (e.preventDefault(), validId && navigate(`/cases/${encodeURIComponent(newId.trim())}`))}>
          <input style={{ width: 170 }} placeholder="Open by case id" value={newId} onChange={(e) => setNewId(e.target.value)} />
          <button disabled={!validId}>Open</button>
        </form>
      </div>
      <ErrorBox error={cases.error} />
      <div className="card flush">
        <table className="table">
          <thead>
            <tr><th>Case id</th><th>Case type</th><th>Atoms</th><th>Started</th><th>Updated</th></tr>
          </thead>
          <tbody>
            {cases.data?.items.map((c) => (
              <tr key={c.case_id}>
                <td><Link to={`/cases/${encodeURIComponent(c.case_id)}`} className="strong mono">{c.case_id}</Link></td>
                <td>
                  {c.case_type
                    ? <Link to={`/case-types/${c.case_type.key}`}>{c.case_type.name}</Link>
                    : <span className="muted small">None</span>}
                </td>
                <td>{c.atom_count}</td>
                <td className="muted small nowrap">{formatDate(c.created_at)}</td>
                <td className="muted small nowrap">{formatDate(c.updated_at)}</td>
              </tr>
            ))}
            {cases.data && cases.data.items.length === 0 && (
              <tr><td colSpan={5} className="muted center">No cases found.</td></tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="pager">
        <span className="muted">{cases.data?.total ?? 0} cases</span>
        <button disabled={page <= 1} onClick={() => set('page', String(page - 1))}>Previous</button>
        <span>Page {page} of {pages}</span>
        <button disabled={page >= pages} onClick={() => set('page', String(page + 1))}>Next</button>
      </div>
    </div>
  )
}
