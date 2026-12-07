import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api, type InputSettings } from '../api'
import { useSchema } from '../hooks'
import ErrorBox from './ErrorBox'

const ANSWER_TYPES = ['text', 'integer', 'number', 'date', 'boolean', 'choice', 'multiple_choice']

/** Admin settings: which atom fields decide the type and rules of an atom's values in cases. */
export default function InputSettingsCard() {
  const qc = useQueryClient()
  const schema = useSchema()
  const settings = useQuery({ queryKey: ['input-settings'], queryFn: () => api<InputSettings>('/api/v1/input-settings') })
  const [draft, setDraft] = useState<InputSettings | null>(null)
  const save = useMutation({
    mutationFn: (s: InputSettings) => api<InputSettings>('/api/v1/input-settings', { method: 'PUT', body: s }),
    onSuccess: (s) => {
      qc.setQueryData(['input-settings'], s)
      qc.invalidateQueries({ queryKey: ['case'] })
      setDraft(null)
    },
  })
  const s = draft ?? settings.data
  if (!s) return null
  const fields = schema.data?.fields ?? []
  const typeField = fields.find((f) => f.key === s.type_field)
  const typeValues = typeField?.type === 'options' ? (typeField.config.choices ?? []).map((c) => c.value) : Object.keys(s.type_map)
  const set = (patch: Partial<InputSettings>) => setDraft({ ...s, ...patch })
  const pick = (label: string, k: keyof InputSettings, types: string[]) => (
    <div className="form-field">
      <label>{label}</label>
      <select value={(s[k] as string | null) ?? ''} onChange={(e) => set({ [k]: e.target.value || null } as Partial<InputSettings>)}>
        <option value="">None</option>
        {fields.filter((f) => types.includes(f.type)).map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}
      </select>
    </div>
  )
  return (
    <details className="card">
      <summary className="strong">What kind of value each atom takes</summary>
      <p className="muted small">
        When a value is saved for an atom in a case, it's checked against a type and rules that come from the atom's own fields. Values
        already saved are kept as they are.
      </p>
      <div className="grid2">
        {pick('Value type comes from', 'type_field', ['options', 'text'])}
        <div className="form-field">
          <label>Otherwise use</label>
          <select value={s.default_type} onChange={(e) => set({ default_type: e.target.value })}>
            {ANSWER_TYPES.filter((t) => !t.includes('choice')).map((t) => <option key={t}>{t}</option>)}
          </select>
        </div>
      </div>
      {s.type_field && (
        <table className="table compact">
          <thead><tr><th>When {typeField?.label ?? s.type_field} is</th><th>The value is</th></tr></thead>
          <tbody>
            {typeValues.map((v) => (
              <tr key={v}>
                <td className="mono">{v}</td>
                <td>
                  <select value={s.type_map[v] ?? ''} onChange={(e) => {
                    const m = { ...s.type_map }
                    if (e.target.value) m[v] = e.target.value
                    else delete m[v]
                    set({ type_map: m })
                  }}>
                    <option value="">(default)</option>
                    {ANSWER_TYPES.map((t) => <option key={t}>{t}</option>)}
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <div className="grid2">
        {pick('Minimum length', 'min_length_field', ['number'])}
        {pick('Maximum length', 'max_length_field', ['number'])}
        {pick('Minimum value', 'min_field', ['number', 'date'])}
        {pick('Maximum value', 'max_field', ['number', 'date'])}
        {pick('Pattern (regex)', 'regex_field', ['text'])}
        {pick('Allowed values', 'choices_field', ['list'])}
        {pick('Formula (@ refers to other atoms)', 'formula_field', ['text'])}
      </div>
      <ErrorBox error={save.error} />
      {draft && (
        <div className="actions">
          <button className="primary" disabled={save.isPending} onClick={() => save.mutate(draft)}>Save</button>
          <button onClick={() => setDraft(null)}>Discard</button>
        </div>
      )}
    </details>
  )
}
