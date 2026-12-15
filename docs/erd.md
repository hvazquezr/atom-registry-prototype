# Entity relationship diagram

The database tables as defined in `backend/app/models.py`. Update this diagram when a migration changes them.

- Solid lines are foreign keys. Dashed lines are links the database doesn't enforce: cases and their
  values share a `case_id`, and publishing copies the field definitions into `schema_version`.
- `app_setting` stands alone.

```mermaid
erDiagram
    app_user {
        uuid id PK
        varchar username UK
        varchar display_name
        varchar password_hash
        text_array roles
        bool is_service_account
        bool is_active
        timestamptz created_at
        timestamptz updated_at
    }
    api_token {
        uuid id PK
        uuid user_id FK
        varchar name
        varchar kind "api | session"
        varchar prefix
        varchar token_hash UK
        text_array scopes
        timestamptz created_at
        timestamptz expires_at
        timestamptz revoked_at
        timestamptz last_used_at
    }
    field_definition {
        uuid id PK
        varchar key UK
        varchar label
        text description
        varchar type "text|number|date|list|options"
        bool required
        jsonb config
        bool calculated
        text expression
        text_array depends_on
        bool time_dependent
        int position
        varchar status
        bool system
        bool published
        timestamptz created_at
        timestamptz updated_at
    }
    schema_version {
        int version PK
        jsonb fields "snapshot of field_definition"
        text notes
        uuid published_by FK
        timestamptz published_at
    }
    relation_type {
        uuid id PK
        varchar key UK
        varchar label
        varchar inverse_label
        text description
        bool directed
        varchar cardinality
        bool allow_cycles
        bool require_note
        jsonb attributes
        varchar status
        timestamptz created_at
        timestamptz updated_at
    }
    atom {
        uuid id PK
        int schema_version FK
        jsonb values "keyed by field_definition.key"
        varchar status
        int revision
        tsvector search_vector
        uuid created_by FK
        uuid updated_by FK
        timestamptz created_at
        timestamptz updated_at
    }
    atom_revision {
        uuid id PK
        uuid atom_id FK "UK with revision"
        int revision
        int schema_version "no FK"
        jsonb values
        varchar status
        jsonb relations
        uuid change_request_id FK
        text summary
        uuid changed_by FK
        timestamptz changed_at
    }
    atom_relation {
        uuid id PK
        uuid relation_type_id FK
        uuid source_atom_id FK
        uuid target_atom_id FK
        text note
        jsonb attributes
        uuid created_by FK
        timestamptz created_at
    }
    change_request {
        uuid id PK
        uuid atom_id FK "null for create"
        varchar kind "create|update|deprecate|restore"
        jsonb proposed_values
        jsonb proposed_relations
        int base_revision
        text comment
        varchar status
        uuid submitted_by FK
        timestamptz submitted_at
        timestamptz updated_at
        uuid reviewed_by FK
        timestamptz reviewed_at
        text review_comment
    }
    app_setting {
        varchar key PK
        jsonb value
        timestamptz updated_at
    }
    case_type {
        uuid id PK
        varchar key UK
        varchar name
        text description
        varchar id_prefix
        varchar status
        uuid created_by FK
        uuid updated_by FK
        timestamptz created_at
        timestamptz updated_at
    }
    case_type_atom {
        uuid case_type_id PK, FK
        uuid atom_id PK, FK
        int position
        bool required
    }
    case_record {
        varchar case_id PK
        uuid case_type_id FK "null = untyped case"
        uuid created_by FK
        timestamptz created_at
        timestamptz updated_at
    }
    case_value {
        uuid id PK
        varchar case_id "UK with atom_id, no FK"
        uuid atom_id FK
        jsonb value
        bool calculated
        int atom_revision
        int revision
        uuid created_by FK
        uuid updated_by FK
        timestamptz created_at
        timestamptz updated_at
    }
    case_value_revision {
        uuid id PK
        varchar case_id "no FK"
        uuid atom_id FK
        int revision
        jsonb value "null = cleared"
        uuid changed_by FK
        timestamptz changed_at
    }

    app_user ||--o{ api_token : "owns"
    app_user |o--o{ schema_version : "published_by"
    app_user |o--o{ atom : "created_by / updated_by"
    app_user |o--o{ change_request : "submitted_by / reviewed_by"
    app_user |o--o{ atom_revision : "changed_by"
    app_user |o--o{ atom_relation : "created_by"
    app_user |o--o{ case_type : "created_by / updated_by"
    app_user |o--o{ case_record : "created_by"
    app_user |o--o{ case_value : "created_by / updated_by"
    app_user |o--o{ case_value_revision : "changed_by"

    field_definition }o..o{ schema_version : "snapshotted into (JSON)"
    schema_version ||--o{ atom : "validates"
    atom ||--o{ atom_revision : "history"
    change_request |o--o{ atom_revision : "produced"
    atom |o--o{ change_request : "proposes change to"
    relation_type ||--o{ atom_relation : "typed by"
    atom ||--o{ atom_relation : "source"
    atom ||--o{ atom_relation : "target"

    case_type ||--o{ case_type_atom : "includes"
    atom ||--o{ case_type_atom : "listed in"
    case_type |o--o{ case_record : "type of"
    case_record ||..o{ case_value : "case_id (logical)"
    case_record ||..o{ case_value_revision : "case_id (logical)"
    atom ||--o{ case_value : "value of"
    atom ||--o{ case_value_revision : "value history"
```
