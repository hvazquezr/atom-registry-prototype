import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, qs, type CaseType } from '../api'
import { useAuth } from '../auth'
import ErrorBox from '../components/ErrorBox'
import { formatDate } from '../hooks'

export default function CaseTypeList() {
  const { can } = useAuth()
  const [q, setQ] = useState('')
  const [showRetired, setShowRetired] = useState(false)
  const types = useQuery({
    queryKey: ['case-types', q, showRetired],
    queryFn: () => api<CaseType[]>(`/api/v1/case-types${qs({ q, status: showRetired ? null : 'active' })}`),
  })

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Case types</h1>
          <div className="muted small">
            A case type is a named collection of atoms. Cases of the type are entered against its atoms.
          </div>
        </div>
        {can('cases:write') && <Link to="/case-types/new" className="button primary">New case type</Link>}
      </div>
      <div className="toolbar">
        <input type="search" className="grow" placeholder="Search case types…" value={q} onChange={(e) => setQ(e.target.value)} />
        <label className="check">
          <input type="checkbox" checked={showRetired} onChange={(e) => setShowRetired(e.target.checked)} /> Show retired
        </label>
      </div>
      <ErrorBox error={types.error} />
      <div className="card flush">
        <table className="table">
          <thead>
            <tr><th>Case type</th><th>Atoms</th><th>Cases</th><th>Updated</th><th /></tr>
          </thead>
          <tbody>
            {types.data?.map((t) => (
              <tr key={t.id}>
                <td>
                  <Link to={`/case-types/${t.key}`} className="strong">{t.name}</Link>
                  {t.status === 'retired' && <span className="pill gray">retired</span>}
                  <div className="muted small mono">{t.key}</div>
                  {t.description && <div className="muted small">{t.description}</div>}
                </td>
                <td>
                  {t.atoms.length}
                  <div className="muted small">{t.atoms.filter((a) => a.required).length} required</div>
                </td>
                <td><Link to={`/cases?case_type=${t.key}`}>{t.case_count}</Link></td>
                <td className="muted small nowrap">{formatDate(t.updated_at)}</td>
                <td className="nowrap">
                  {can('cases:write') && t.status === 'active' && (
                    <Link to={`/cases/new?type=${t.key}`}>New case</Link>
                  )}
                </td>
              </tr>
            ))}
            {types.data?.length === 0 && (
              <tr><td colSpan={5} className="muted center">No case types yet.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
