"""Cases API (part of /api/v1): atom values saved under a case id."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.orm import Session

from app.auth import Principal, require
from app.db import get_db
from app.schemas import CaseCreate, CaseTypeCreate, CaseTypeUpdate, CaseValue, CaseValues, InputSettings
from app.services import case_types as type_service
from app.services import cases as case_service
from app.services import inputs as input_service

router = APIRouter(prefix="/api/v1", tags=["cases"])
read = require("cases:read")
write = require("cases:write")

CaseId = Annotated[str, Path(description="The case id: 1 to 100 letters, digits, '.', '_', ':' or '-'.", examples=["CASE-0001"])]
CaseTypeRef = Annotated[str, Path(description="The case type's key (patient_intake) or id.")]
AtomRef = Annotated[str, Path(description="The atom's id, or its name in lowercase with underscores (first_name).")]


@router.get("/cases", summary="List cases, most recently changed first")
def list_cases(
    q: str | None = Query(None, description="Part of the case id"),
    atom_id: uuid.UUID | None = Query(None, description="Only cases with a value for this atom"),
    case_type: str | None = Query(None, description="Only cases of this case type (key or id); none for cases without a type"),
    page: int = 1,
    page_size: int = Query(25, le=100),
    db: Session = Depends(get_db),
    _: Principal = Depends(read),
):
    return case_service.list_cases(db, q, atom_id, page, page_size, case_type)


@router.post(
    "/cases",
    status_code=201,
    summary="Start a case of a case type",
    description=(
        "Send `{\"case_type\": \"<key or id>\", \"values\": {...}}`, and optionally a `case_id` (otherwise the next "
        "PREFIX-0001 style id of the type). Values must be the type's atoms, with every required one; every problem "
        "comes back together in one 422. 409 when the case id is taken. Returns the whole case."
    ),
)
def create_case(body: CaseCreate, db: Session = Depends(get_db), p: Principal = Depends(write)):
    out = case_service.create(db, p.user, body.case_type, body.values, body.case_id)
    db.commit()
    return out


@router.get(
    "/cases/{case_id}/atoms",
    summary="All atoms in a case, with their values",
    description=(
        "Every atom that has a value in the case. `values` maps each atom's key (its name in lowercase with "
        "underscores) to its value; `atoms` has each atom with its value, type and who last changed it. "
        "Calculated atoms are worked out from the other values in the case. 404 when the case has no values."
    ),
)
def get_case(case_id: CaseId, db: Session = Depends(get_db), _: Principal = Depends(read)):
    return case_service.get_case(db, case_id)


@router.post(
    "/cases/{case_id}/atoms",
    summary="Save atom values in a case (starts the case if it's new)",
    description=(
        "Send `{\"values\": {\"<atom id or key>\": value, ...}}`. Only the atoms sent change; null clears one. "
        "Each value is checked against the kind of value its atom takes; every problem comes back together "
        "in one 422 and nothing is saved. Calculated atoms can't be sent. Returns the whole case."
    ),
)
def save_values(case_id: CaseId, body: CaseValues, db: Session = Depends(get_db), p: Principal = Depends(write)):
    out = case_service.save(db, p.user, case_id, body.values)
    db.commit()
    return out


@router.get("/cases/{case_id}/atoms/{atom}", summary="One atom's value in a case")
def get_value(case_id: CaseId, atom: AtomRef, db: Session = Depends(get_db), _: Principal = Depends(read)):
    return case_service.get_value(db, case_id, atom)


@router.put("/cases/{case_id}/atoms/{atom}", summary="Set one atom's value in a case")
def put_value(case_id: CaseId, atom: AtomRef, body: CaseValue, db: Session = Depends(get_db), p: Principal = Depends(write)):
    out = case_service.save(db, p.user, case_id, {atom: body.value})
    db.commit()
    return out


@router.delete("/cases/{case_id}/atoms/{atom}", status_code=204, summary="Clear one atom's value in a case")
def clear_value(case_id: CaseId, atom: AtomRef, db: Session = Depends(get_db), p: Principal = Depends(write)):
    case_service.get_value(db, case_id, atom)  # 404 when there's nothing to clear
    case_service.save(db, p.user, case_id, {atom: None})
    db.commit()
    return Response(status_code=204)


@router.get("/cases/{case_id}/history", summary="Every change to the case's entered values, newest first")
def case_history(case_id: CaseId, db: Session = Depends(get_db), _: Principal = Depends(read)):
    return case_service.history(db, case_id)


# --- Case types --------------------------------------------------------------------------


@router.get("/case-types", summary="List case types", tags=["case types"])
def list_case_types(
    q: str | None = Query(None, description="Part of the name or key"),
    status: str | None = Query(None, description="active or retired"),
    db: Session = Depends(get_db),
    _: Principal = Depends(read),
):
    return type_service.list_case_types(db, q, status)


@router.post("/case-types", status_code=201, summary="Create a case type: a named collection of atoms", tags=["case types"])
def create_case_type(body: CaseTypeCreate, db: Session = Depends(get_db), p: Principal = Depends(write)):
    ct = type_service.create(db, p.user, body.model_dump(exclude_none=True, mode="json"))
    db.commit()
    return type_service.serialize(db, ct)


@router.get("/case-types/{case_type}", summary="A case type with its atoms", tags=["case types"])
def get_case_type(case_type: CaseTypeRef, db: Session = Depends(get_db), _: Principal = Depends(read)):
    return type_service.serialize(db, type_service.get(db, case_type))


@router.patch(
    "/case-types/{case_type}",
    summary="Change a case type",
    description="Only the fields sent change; `atoms` replaces the whole list. Values already entered for atoms taken "
                "out of the type stay in their cases.",
    tags=["case types"],
)
def update_case_type(case_type: CaseTypeRef, body: CaseTypeUpdate, db: Session = Depends(get_db), p: Principal = Depends(write)):
    ct = type_service.update(db, p.user, case_type, body.model_dump(exclude_none=True, mode="json"))
    db.commit()
    return type_service.serialize(db, ct)


@router.delete("/case-types/{case_type}", status_code=204, summary="Delete a case type no case uses", tags=["case types"])
def delete_case_type(case_type: CaseTypeRef, db: Session = Depends(get_db), _: Principal = Depends(write)):
    type_service.delete(db, case_type)
    db.commit()
    return Response(status_code=204)


@router.get(
    "/atoms/{atom}/input",
    summary="The kind of value an atom takes in a case",
    description="Its key, type (text, integer, number, date, boolean, choice or multiple_choice), rules, and whether it's calculated.",
)
def atom_input(atom: AtomRef, db: Session = Depends(get_db), _: Principal = Depends(require("atoms:read"))):
    return case_service.describe_atom(case_service.Atoms(db).resolve(atom))


@router.get("/input-settings", summary="How atom fields decide the kind of value an atom takes")
def get_input_settings(db: Session = Depends(get_db), _: Principal = Depends(require("atoms:read"))):
    return input_service.input_settings(db)


@router.put("/input-settings", summary="Change how atom fields decide the kind of value an atom takes (schema admins)")
def put_input_settings(body: InputSettings, db: Session = Depends(get_db), _: Principal = Depends(require("schema:admin"))):
    out = input_service.save_input_settings(db, body.model_dump(exclude_unset=True))
    db.commit()
    return out
