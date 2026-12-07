"""Cases API (part of /api/v1): atom values saved under a case id."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.orm import Session

from app.auth import Principal, require
from app.db import get_db
from app.schemas import CaseValue, CaseValues, InputSettings
from app.services import cases as case_service
from app.services import inputs as input_service

router = APIRouter(prefix="/api/v1", tags=["cases"])
read = require("cases:read")
write = require("cases:write")

CaseId = Annotated[str, Path(description="The case id: 1 to 100 letters, digits, '.', '_', ':' or '-'.", examples=["CASE-0001"])]
AtomRef = Annotated[str, Path(description="The atom's id, or its name in lowercase with underscores (first_name).")]


@router.get("/cases", summary="List cases, most recently changed first")
def list_cases(
    q: str | None = Query(None, description="Part of the case id"),
    atom_id: uuid.UUID | None = Query(None, description="Only cases with a value for this atom"),
    page: int = 1,
    page_size: int = Query(25, le=100),
    db: Session = Depends(get_db),
    _: Principal = Depends(read),
):
    return case_service.list_cases(db, q, atom_id, page, page_size)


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
