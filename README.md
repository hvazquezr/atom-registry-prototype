# Atom Registry (prototype)

A registry of **atoms**: data elements whose values are saved under a **case id**. A **case type** is a
named collection of atoms, and cases are entered against a case type. Admins define which fields an atom has (the *meta atom*), people
manage atoms through a reviewed workflow, and other systems use a token-protected API to search, read,
create and update atoms and to save and read the values in a case.

- **Meta atom.** Fields of type text, number, date, list or options (single or multiple choice).
  Each can be mandatory or optional, with range, length and regex rules. Calculated fields are single
  [CEL](https://cel.dev) expressions over other fields, with `today()` and `now()`. Field edits go to a
  draft and become live when the schema is published as a new version.
- **Relations.** Typed links between atoms: *Depends on*, *Includes* and *Required if* out of the box,
  each with a note. Admins can add types with their own direction, cardinality and loop rules.
- **Cases.** Atom values are saved with a case id. There's no form to define first: the atoms that share
  a case id make up that case's form. On the *Cases* page, type a case id, add atoms and fill in their
  values; or send them to `POST /api/v1/cases/{case_id}/atoms`. `GET /api/v1/cases/{case_id}/atoms`
  returns every atom in the case with its value. Each value is checked against the kind of value its
  atom takes (text, integer, number, date, yes/no or a choice, with rules), which comes from the atom's
  own fields. Values save directly without review, and every change is kept in the case's history.
- **Case types and case records.** A case type is a named collection of atoms that users define on the
  *Case types* page: pick atoms, order them and mark which are required. *New case* starts a case of a
  type: choose the type, fill in its atoms and save; the case gets the next id from the type's prefix
  (`PERSON-0001`) unless you give one. A case of a type takes only the type's atoms and must have a value
  for each required one. Cases started without a type (by saving values under a new case id) still take
  any atom. A case type in use can be retired (no new cases) but not deleted.
- **Calculated atoms.** An atom with a **Formula** gets its value in a case from other atoms' values.
  Refer to other atoms with `@` and their name in lowercase with underscores, e.g. `@weight / (@height * @height)`;
  typing `@` in the formula box suggests atoms. When the atom is approved, each `@name` becomes a
  *Calculated from* link (kept in step with the formula, never edited by hand), so renaming an input
  atom later doesn't break the formula. In a case the atom is read-only and fills in once every input
  has a value in the same case; loops are refused.
- **Permanent keys, drafts and versions** *(this branch only; `main` stays the simple version)*. Every atom has a
  permanent key, `entity.property` (`party.org_name`), set when it is proposed and never changed or reused. Proposing
  an atom makes it at once as a **draft** under that key, so others can look it up (`GET /api/v1/atoms/party.org_name`)
  and build against it while it waits; drafts take no case values and can't join case types. Approving the proposal
  **publishes** it as version 1, and each approved change is the next version. A rejected or withdrawn draft is
  abandoned and its key stays taken. Reads return the latest published version; ask for an older one with
  `?version=N`, `party.org_name@N` or `/atoms/party.org_name/versions/N`. A change to the kind of value an atom takes
  is refused: that changes its meaning, so it needs a new atom with a new key. Atoms that existed before get
  `atom.<name>` keys. Cases and case types work exactly as on `main`.
- **Reviews.** Every create, edit, relation change or deprecation of an atom is a change request. Anyone with the reviewer role can approve it, except the
  person who submitted it. Admins can approve their own requests too.
- **History.** Every approved change writes a full revision (values and relations).

## Run it

With Docker:

```bash
docker compose up --build
```

Then open http://localhost:5173 and sign in as `admin`, `editor`, `reviewer` or `cases` (password `changeme`,
set with `ATOM_SEED_PASSWORD`). Demo fields and atoms are loaded unless `SEED_DEMO=` is empty. The API
docs are at http://localhost:8000/docs.

Without Docker (Python 3.12+, Node 22+, Postgres 16):

```bash
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env              # point ATOM_DATABASE_URL at your database
alembic upgrade head
python -m app.cli seed --demo
uvicorn app.main:app --reload     # http://localhost:8000

cd ../frontend
npm install && npm run dev        # http://localhost:5173
```

Tests use a separate database (`atoms_test` by default; override with `ATOM_DATABASE_URL`):

```bash
cd backend && pytest
```

## How it fits together

```
React app ──/internal──┐
                       ├── FastAPI ── services ── Postgres
Other systems ─/api/v1─┘
```

| Table | Holds |
| --- | --- |
| `field_definition` | Draft field definitions: type, rules (`config` JSONB), expression, dependencies |
| `schema_version` | Published snapshots of the fields; atoms record the version they were validated against |
| `relation_type` | Link types: labels both ways, direction, cardinality, loops allowed, note required |
| `atom` | Current values (JSONB, GIN-indexed), status, revision, full-text search vector |
| `atom_relation` | Edges: type, source, target, note, attributes |
| `change_request` | Proposed values and relation changes, base revision, review outcome |
| `atom_revision` | Snapshot of values and relations after each approved change |
| `case_type`, `case_type_atom` | Case types and their atoms, in order, with whether each is required |
| `case_record` | One row per case: its id and case type (null for untyped cases) |
| `case_value`, `case_value_revision` | One value per (case id, atom), JSONB, with whether it's calculated; a row for every change to an entered value |
| `app_setting` | Admin settings, such as which atom fields decide the type and rules of an atom's values |
| `app_user`, `api_token` | Users with roles; hashed tokens with scopes |

**Validation** runs on submission and again on approval: unknown or read-only keys, required, type,
ranges and lengths, regex (RE2, so patterns can't hang the server), options, then calculated fields,
then rules on the calculated results. All problems come back together in one 422 response.

**Calculated fields** are parsed when saved. The server rejects unknown fields or functions,
self-references and loops between calculated fields, and dry-runs the expression with sample values
to catch type errors. Expressions have no I/O, and their length and size are capped. Extra functions:
`today()`, `now()`, `date("2026-01-31")`, `days_between(a, b)`. Fields that use `today()` or `now()`,
directly or through another field, are recalculated whenever an atom is read. To keep their stored
copy searchable, run `python -m app.cli refresh-time-dependent` daily (cron) or call
`POST /internal/jobs/refresh-time-dependent`. Publishing a changed expression recalculates existing
atoms in the background.

**Relations** are checked on submission and on approval: no self-links or duplicates, cardinality,
and no loops for types that refuse them. `GET /api/v1/atoms/{id}/graph?depth=3` walks the links with
a recursive query.

**Cases.** Atoms are named by id or by their `@` name (`first_name`). The kind of value an atom takes
comes from its own values: by default the `data_type` field picks the type (`string`→text, `integer`,
`decimal`→number, `date`, `boolean`→yes/no) and `max_length` limits text. Schema admins change this
mapping under *Fields → What kind of value each atom takes* (or `PUT /api/v1/input-settings`). Calculated
values are worked out again on every read, so formulas that use `today()` stay current. Deprecated
atoms keep their values but take no new ones.

## Auth

Send `Authorization: Bearer <token>` on every request. The web app gets a session token from
`POST /internal/auth/login`. Scripts and other systems use API tokens, created on the API tokens page
or with `POST /internal/tokens`. A token can have fewer scopes than its user, never more.

| Role | Scopes |
| --- | --- |
| viewer | `atoms:read`, `cases:read` |
| atom_editor (Atom editor) | `atoms:read`, `atoms:write` (submit change requests) |
| reviewer | `atoms:read`, `atoms:approve` |
| case_manager (Case manager) | `atoms:read`, `cases:read`, `cases:write` (start cases, save and clear values, manage case types) |
| admin | all, including `schema:admin` and `users:admin` |

An external identity provider (OIDC/JWT) can be added later in `app/auth.py` without changing routes.

## API examples

```bash
TOKEN=atr_...
# search: text plus field filters
curl -H "Authorization: Bearer $TOKEN" \
  "localhost:8000/api/v1/atoms?q=name&filter[tags]=pii&filter[max_length][gte]=50&sort=-updated_at"

# propose a new atom with a relation (returns 202 and the change request)
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  localhost:8000/api/v1/atoms -d '{
    "values": {"name": "Email", "code": "CON-001", "data_type": "string"},
    "relations": [{"type": "dependency", "target_atom_id": "<uuid>", "note": "Validated against it"}]
  }'

# propose an edit (only the fields that change; null clears one)
curl -X PATCH -H "Authorization: Bearer $TOKEN" -H "If-Match: 3" -H "Content-Type: application/json" \
  localhost:8000/api/v1/atoms/<uuid> -d '{"values": {"max_length": 320}}'

```

```bash
# cases: save atom values under a case id (starts the case if it's new); null clears a value
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  localhost:8000/api/v1/cases/CASE-0004/atoms -d '{"values": {"first_name": "Grace", "last_name": "Hopper"}}'

# every atom in a case, with its value
curl -H "Authorization: Bearer $TOKEN" localhost:8000/api/v1/cases/CASE-0004/atoms
# → {"case_id": "CASE-0004", "values": {"first_name": "Grace", "last_name": "Hopper", "full_name": "Grace Hopper"}, "atoms": [...]}

# list cases (optionally only those with a value for one atom)
curl -H "Authorization: Bearer $TOKEN" "localhost:8000/api/v1/cases?q=CASE&atom_id=<uuid>"
```

Filter operators: `eq` (default), `ne`, `in` (comma-separated), `gt`, `gte`, `lt`, `lte`,
`contains`, `exists`. The full reference is at `/docs`.

## Cases API

| Method and path | Does | Scope |
| --- | --- | --- |
| `GET /api/v1/cases` | List cases, most recently changed first: `q` (part of the case id), `atom_id`, `case_type` (key or id, or `none`), `page`, `page_size` | `cases:read` |
| `POST /api/v1/cases` | Start a case of a case type: `{"case_type": "person", "case_id": "optional", "values": {...}}` (201; 409 if the id is taken) | `cases:write` |
| `GET /api/v1/cases/{case_id}/atoms` | Every atom in the case, with its value | `cases:read` |
| `POST /api/v1/cases/{case_id}/atoms` | Save values: `{"values": {"<atom id or key>": value}}`; null clears one | `cases:write` |
| `GET /api/v1/cases/{case_id}/atoms/{atom}` | One atom's value in the case | `cases:read` |
| `PUT /api/v1/cases/{case_id}/atoms/{atom}` | Set one value: `{"value": ...}` | `cases:write` |
| `DELETE /api/v1/cases/{case_id}/atoms/{atom}` | Clear one value | `cases:write` |
| `GET /api/v1/cases/{case_id}/history` | Every change to the case's entered values, newest first | `cases:read` |
| `GET /api/v1/atoms/{atom}/input` | The kind of value an atom takes, and whether it's calculated | `atoms:read` |
| `GET /api/v1/case-types` | List case types with their atoms and how many cases use each: `q`, `status` | `cases:read` |
| `POST /api/v1/case-types` | Create one: `{"name": "Person", "atoms": [{"atom": "first_name", "required": true}, ...]}`; `key`, `description` and `id_prefix` are optional | `cases:write` |
| `GET /api/v1/case-types/{key or id}` | A case type with its atoms, in order | `cases:read` |
| `PATCH /api/v1/case-types/{key or id}` | Change it; `atoms` replaces the list, `status` is `active` or `retired` | `cases:write` |
| `DELETE /api/v1/case-types/{key or id}` | Delete one no case uses (409 otherwise) | `cases:write` |

`case_type` is null for a case without a type. `missing` lists the type's required atoms that have no
value (atoms made required after the case was saved). On a typed case each atom also has `in_case_type`,
false for values kept after the atom was taken out of the type. A case id is 1 to 100 letters, digits, `.`, `_`, `:` or `-`. A case looks like this:

```json
{
  "case_id": "PERSON-0001",
  "case_type": {"id": "…", "key": "person", "name": "Person", "status": "active"},
  "values": {"first_name": "Ada", "last_name": "Lovelace", "full_name": "Ada Lovelace"},
  "atoms": [
    {"atom": {"id": "…", "key": "first_name", "name": "First name", "status": "active", "revision": 1, "values": {…}},
     "key": "first_name", "value": "Ada", "type": "text", "calculated": false, "revision": 1,
     "updated_at": "…", "updated_by_name": "Casey Cases"},
    …
  ],
  "missing": [],
  "errors": [],
  "created_at": "…", "updated_at": "…"
}
```

| Status | When |
| --- | --- |
| 422 `validation_failed` | A bad value (wrong type, out of range), an unknown atom, a calculated atom sent directly, a deprecated atom, a calculation that fails, an atom that isn't in the case's type (`not_in_case_type`) or a required one left empty (`required`). Every problem is listed in `details` and nothing is saved. |
| 400 `bad_case_id`, `ambiguous_atom` | A case id with other characters, or an atom name more than one atom goes by (use its id) |
| 404 | A case with no values, or an atom with no value in the case |

Upgrading from the forms version: `alembic upgrade head` copies each record into a case (its case id is
the record's id), then drops forms and records. Record managers become case managers. The case types
migration gives every existing case a case record with no type, so those cases work as before.

## Settings

All settings are environment variables (see `backend/.env.example`):

| Variable | Default | Meaning |
| --- | --- | --- |
| `ATOM_DATABASE_URL` | local `atoms` database | SQLAlchemy URL |
| `ATOM_TIMEZONE` | `UTC` | Time zone for `today()` |
| `ATOM_ALLOW_SELF_APPROVAL` | `false` | Let reviewers approve their own requests |
| `ATOM_SESSION_TOKEN_HOURS` | `12` | Lifetime of web sessions |
| `ATOM_MAX_GRAPH_DEPTH` | `5` | Deepest graph traversal allowed |
| `ATOM_CORS_ORIGINS` | `http://localhost:5173` | Browser origins allowed to call the API |

## Not in this prototype

- Login through the larger system's identity provider.
- A scheduler for the daily refresh; use cron or the endpoint.
- Approval for schema changes (admins publish directly).
