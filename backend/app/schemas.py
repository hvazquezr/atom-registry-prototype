"""Request bodies. Responses are plain JSON built by the services."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

FieldType = Literal["text", "number", "date", "list", "options"]


class FieldCreate(BaseModel):
    key: str = Field(..., examples=["unit_price"])
    label: str
    description: str = ""
    type: FieldType
    required: bool = False
    config: dict[str, Any] = Field(default_factory=dict)
    calculated: bool = False
    expression: str | None = Field(None, examples=["unit_price * quantity"])
    position: int | None = None


class FieldUpdate(BaseModel):
    key: str | None = None
    label: str | None = None
    description: str | None = None
    type: FieldType | None = None
    required: bool | None = None
    config: dict[str, Any] | None = None
    calculated: bool | None = None
    expression: str | None = None
    position: int | None = None


class ExpressionCheck(BaseModel):
    expression: str
    type: FieldType = "text"
    config: dict[str, Any] = Field(default_factory=dict)
    key: str = Field("_preview", description="Key of the field being edited, so it is excluded from its own inputs.")
    values: dict[str, Any] | None = Field(None, description="Optional values to test the expression with.")


class Reorder(BaseModel):
    keys: list[str]


class Publish(BaseModel):
    notes: str = ""


class RelationTypeCreate(BaseModel):
    key: str = Field(..., examples=["derived_from"])
    label: str
    inverse_label: str = ""
    description: str = ""
    directed: bool = True
    cardinality: Literal["one_to_one", "one_to_many", "many_to_one", "many_to_many"] = "many_to_many"
    allow_cycles: bool = True
    require_note: bool = True
    attributes: list[dict[str, Any]] = Field(default_factory=list)


class RelationTypeUpdate(BaseModel):
    label: str | None = None
    inverse_label: str | None = None
    description: str | None = None
    directed: bool | None = None
    cardinality: Literal["one_to_one", "one_to_many", "many_to_one", "many_to_many"] | None = None
    allow_cycles: bool | None = None
    require_note: bool | None = None
    attributes: list[dict[str, Any]] | None = None
    status: Literal["active", "deprecated"] | None = None


class RelationAdd(BaseModel):
    type: str
    target_atom_id: uuid.UUID
    direction: Literal["out", "in"] = "out"
    note: str = ""
    attributes: dict[str, Any] = Field(default_factory=dict)


class RelationChanges(BaseModel):
    add: list[RelationAdd] = Field(default_factory=list)
    remove: list[uuid.UUID] = Field(default_factory=list)


class AtomCreate(BaseModel):
    key: str | None = Field(None, description="Permanent key, entity.property. It can never change or be reused. "
                                              "Defaults to atom.<name in lowercase with underscores>.",
                            examples=["party.org_name"])
    values: dict[str, Any]
    relations: list[RelationAdd] = Field(default_factory=list)
    comment: str = ""


class AtomPreview(BaseModel):
    values: dict[str, Any]
    atom_id: uuid.UUID | None = Field(None, description="Preview a patch on this atom instead of a new atom.")


class AtomPatch(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict, description="Only the fields to change. null clears a value.")
    relations: RelationChanges = Field(default_factory=RelationChanges)
    base_revision: int | None = Field(None, description="Revision you edited. Also accepted as the If-Match header.")
    comment: str = ""


class StatusChange(BaseModel):
    base_revision: int | None = None
    comment: str = ""


class ChangeRequestCreate(BaseModel):
    kind: Literal["create", "update", "deprecate", "restore"]
    atom_id: uuid.UUID | None = None
    key: str | None = Field(None, description="For create: the new atom's permanent key (entity.property).")
    values: dict[str, Any] = Field(default_factory=dict)
    relations: RelationChanges = Field(default_factory=RelationChanges)
    base_revision: int | None = None
    comment: str = ""


class ChangeRequestRevise(BaseModel):
    values: dict[str, Any] | None = None
    relations: RelationChanges | None = None
    comment: str | None = None


class Review(BaseModel):
    comment: str = ""


class Login(BaseModel):
    username: str
    password: str


class TokenCreate(BaseModel):
    name: str
    scopes: list[str] | None = Field(None, description="Defaults to everything your roles allow.")
    expires_at: dt.datetime | None = None
    user_id: uuid.UUID | None = Field(None, description="Admins can create tokens for service accounts.")


class UserCreate(BaseModel):
    username: str
    display_name: str = ""
    password: str | None = Field(None, description="Leave empty for service accounts that only use API tokens.")
    roles: list[str] = Field(default_factory=lambda: ["viewer"])
    is_service_account: bool = False


class UserUpdate(BaseModel):
    display_name: str | None = None
    password: str | None = None
    roles: list[str] | None = None
    is_active: bool | None = None


# --- Cases ------------------------------------------------------------------------------


class InputSettings(BaseModel):
    type_field: str | None = None
    type_map: dict[str, str] | None = None
    default_type: str | None = None
    min_length_field: str | None = None
    max_length_field: str | None = None
    min_field: str | None = None
    max_field: str | None = None
    regex_field: str | None = None
    choices_field: str | None = None
    formula_field: str | None = None


class CaseValues(BaseModel):
    values: dict[str, Any] = Field(
        ...,
        description="Values keyed by atom id or by the atom's name in lowercase with underscores (as after @ in "
                    "formulas, e.g. first_name). Only the atoms you send change; null clears a value.",
        examples=[{"first_name": "Ada", "last_name": "Lovelace"}],
    )


class CaseValue(BaseModel):
    value: Any = Field(..., description="The atom's value in this case; null clears it.")


class CaseTypeAtomIn(BaseModel):
    atom: str = Field(..., description="The atom's id, or its name in lowercase with underscores (first_name).")
    required: bool = Field(False, description="Whether every case of this type must have a value for it. "
                                              "Calculated atoms are never required.")


class CaseTypeCreate(BaseModel):
    name: str = Field(..., examples=["Patient intake"])
    key: str | None = Field(None, description="Lowercase with underscores. Defaults to the name in that form.",
                            examples=["patient_intake"])
    description: str | None = None
    id_prefix: str | None = Field(None, description="New cases of this type get ids PREFIX-0001, PREFIX-0002, ... "
                                                    "Defaults to the key in capitals.", examples=["PATIENT-INTAKE"])
    atoms: list[CaseTypeAtomIn] = Field(..., description="The type's atoms, in the order a case shows them.")


class CaseTypeUpdate(BaseModel):
    name: str | None = None
    key: str | None = None
    description: str | None = None
    id_prefix: str | None = None
    status: str | None = Field(None, description="active, or retired (no new cases).")
    atoms: list[CaseTypeAtomIn] | None = Field(None, description="Replaces the whole list when sent.")


class CaseCreate(BaseModel):
    case_type: str = Field(..., description="The case type's key or id.", examples=["patient_intake"])
    case_id: str | None = Field(None, description="Leave out to get the next id from the type's prefix (PREFIX-0001).")
    values: dict[str, Any] = Field(default_factory=dict, description="Values keyed by atom id or atom key. "
                                   "Only the type's atoms, and every required one.",
                                   examples=[{"first_name": "Ada", "last_name": "Lovelace"}])
