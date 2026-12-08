export type FieldType = 'text' | 'number' | 'date' | 'list' | 'options'

export interface Choice {
  value: string
  label?: string
}

export interface FieldConfig {
  min_length?: number
  max_length?: number
  regex?: string
  regex_message?: string
  placeholder?: string
  min?: number | string
  max?: number | string
  integer_only?: boolean
  unit?: string
  choices?: Choice[]
  multiple?: boolean
  min_selected?: number
  max_selected?: number
  item_type?: 'text' | 'number' | 'date'
  item?: FieldConfig
  min_items?: number
  max_items?: number
  unique_items?: boolean
}

export interface Field {
  id?: string
  key: string
  label: string
  description: string
  type: FieldType
  required: boolean
  config: FieldConfig
  calculated: boolean
  expression: string | null
  depends_on: string[]
  time_dependent: boolean
  position: number
  status?: 'active' | 'deprecated'
  system?: boolean
  published?: boolean
}

export type Values = Record<string, unknown>

export interface Atom {
  id: string
  /** Permanent key, entity.property. Never changes or gets reused. */
  key: string
  schema_version: number
  /** draft: proposed, not yet published. abandoned: a draft that was rejected or withdrawn. */
  status: 'draft' | 'active' | 'deprecated' | 'abandoned'
  revision: number
  /** The published version; null for a draft. */
  version: number | null
  values: Values
  created_at: string
  updated_at: string
  pending_change_requests?: number
}

export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export interface RelationType {
  id: string
  key: string
  label: string
  inverse_label: string
  description: string
  directed: boolean
  cardinality: 'one_to_one' | 'one_to_many' | 'many_to_one' | 'many_to_many'
  allow_cycles: boolean
  require_note: boolean
  attributes: (Omit<Field, 'expression'> & { expression?: boolean })[]
  status: 'active' | 'deprecated'
}

export interface Relation {
  id: string
  type: string
  type_label: string
  label: string
  direction: 'out' | 'in'
  note: string
  other_atom_id: string
  other_atom_name: string | null
  source_atom_id: string
  target_atom_id: string
  attributes?: Values
}

export interface RelationAdd {
  type: string
  target_atom_id: string
  direction: 'out' | 'in'
  note: string
  attributes?: Values
}

export interface ChangeRequest {
  id: string
  atom_id: string | null
  atom_name: string | null
  atom_status: string | null
  atom_key: string | null
  kind: 'create' | 'update' | 'deprecate' | 'restore'
  proposed_values: Values
  proposed_relations: { add?: RelationAdd[]; remove?: string[] }
  base_revision: number | null
  comment: string
  status: 'pending' | 'approved' | 'rejected' | 'withdrawn'
  submitted_by: string
  submitted_by_name: string | null
  submitted_at: string
  reviewed_by_name: string | null
  reviewed_at: string | null
  review_comment: string
  stale: boolean
  can_review?: boolean
  current_values?: Values | null
  current_revision?: number | null
  relation_targets?: Record<string, string>
  relations_removed?: Relation[]
}

export interface Revision {
  revision: number
  schema_version: number
  values: Values
  status: string
  relations: Relation[]
  summary: string
  changed_by_name: string | null
  changed_at: string
}

export interface Schema {
  version: number
  published_at: string
  fields: Field[]
  relation_types: RelationType[]
}

export interface Me {
  id: string
  username: string
  display_name: string
  roles: string[]
  scopes: string[]
}

export interface FieldError {
  field: string
  code: string
  message: string
}

export class ApiError extends Error {
  status: number
  code: string
  details: unknown

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message)
    this.status = status
    this.code = code
    this.details = details
  }

  get fieldErrors(): FieldError[] {
    return Array.isArray(this.details) ? (this.details as FieldError[]) : []
  }
}

const TOKEN_KEY = 'atom-registry-token'

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t: string) => localStorage.setItem(TOKEN_KEY, t),
  clear: () => localStorage.removeItem(TOKEN_KEY),
}

let onUnauthorized: () => void = () => {}
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn
}

export async function api<T>(path: string, options: { method?: string; body?: unknown; headers?: Record<string, string> } = {}): Promise<T> {
  const headers: Record<string, string> = { ...(options.headers ?? {}) }
  const token = tokenStore.get()
  if (token) headers.Authorization = `Bearer ${token}`
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  const res = await fetch(path, {
    method: options.method ?? (options.body !== undefined ? 'POST' : 'GET'),
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  })
  if (res.status === 204) return undefined as T
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    if (res.status === 401 && !path.endsWith('/auth/login')) onUnauthorized()
    const err = data?.error ?? {}
    throw new ApiError(res.status, err.code ?? 'error', err.message ?? res.statusText, err.details)
  }
  return data as T
}

export function qs(params: Record<string, string | number | undefined | null>): string {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') p.append(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}

export function atomName(values: Values | null | undefined, fallback = 'Untitled'): string {
  const n = values?.name
  return typeof n === 'string' && n ? n : fallback
}

// --- Cases --------------------------------------------------------------------------------

export type InputType = 'text' | 'number' | 'date' | 'options' | 'boolean'

/** The kind of value an atom takes in a case, worked out from the atom's own fields. */
export interface AtomInputSpec {
  type: InputType
  answer_type: string
  config: FieldConfig
}

export interface AtomInput {
  atom_id: string
  key: string
  name: string
  status: string
  description: string
  type: string
  input: AtomInputSpec
  calculated: boolean
  formula: string | null
}

export interface CaseAtom {
  atom: { id: string; key: string; name: string; status: string; revision: number; values: Values }
  key: string
  value: unknown
  type: string
  input: AtomInputSpec
  calculated: boolean
  revision: number
  atom_revision: number
  created_at: string
  updated_at: string
  updated_by_name: string | null
  /** Only on cases of a case type: false when the atom has since been taken out of the type. */
  in_case_type?: boolean
}

export interface CaseTypeRef {
  id: string
  key: string
  name: string
  status: 'active' | 'retired'
}

export interface CaseTypeAtom extends AtomInput {
  required: boolean
  position: number
}

/** A named collection of atoms. A case of the type is entered against these atoms. */
export interface CaseType extends CaseTypeRef {
  description: string
  id_prefix: string
  atoms: CaseTypeAtom[]
  case_count: number
  created_at: string | null
  created_by_name: string | null
  updated_at: string | null
  updated_by_name: string | null
}

export interface Case {
  case_id: string
  case_type: CaseTypeRef | null
  values: Values
  atoms: CaseAtom[]
  missing: { atom_id: string; key: string; name: string }[]
  errors: { atom_id: string; key: string; message: string }[]
  created_at: string
  created_by_name: string | null
  updated_at: string
  updated_by_name: string | null
  deleted?: boolean
}

export interface CaseSummary {
  case_id: string
  case_type: CaseTypeRef | null
  atom_count: number
  created_at: string
  updated_at: string
}

export interface CaseChange {
  atom_id: string
  key: string | null
  atom_name: string | null
  revision: number
  value: unknown
  cleared: boolean
  changed_by_name: string | null
  changed_at: string
}

export interface InputSettings {
  type_field: string | null
  type_map: Record<string, string>
  default_type: string
  min_length_field: string | null
  max_length_field: string | null
  min_field: string | null
  max_field: string | null
  regex_field: string | null
  choices_field: string | null
  formula_field: string | null
}

/** The name an atom goes by after @ in formulas, e.g. "Date of birth" -> date_of_birth. */
export function refName(name: unknown): string {
  let s = String(name ?? '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '')
  if (s && !/^[a-z]/.test(s)) s = 'a_' + s
  return s
}

export const ROLE_LABELS: Record<string, string> = {
  viewer: 'Viewer', atom_editor: 'Atom editor', reviewer: 'Reviewer', case_manager: 'Case manager', admin: 'Admin',
}
