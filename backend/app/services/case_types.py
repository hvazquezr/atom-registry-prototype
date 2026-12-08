"""Case types: named collections of atoms.

A case type lists the atoms a case of that type is entered against, in order, and which of them a
case must have a value for. Cases entered against a type take only that type's atoms. Cases that
were started without a type (by saving values under a new case id) take any atom, as before.

  * A case type goes by a key (lowercase with underscores, from its name) or its id.
  * New cases of a type get ids made from the type's id prefix: PREFIX-0001, PREFIX-0002, ...
  * A type in use can't be deleted; retire it instead (status "retired"), so no new cases start.
"""

from __future__ import annotations

import re
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import AppError, ValidationFailed, bad_request, conflict, field_error, not_found
from app.models import CaseRecord, CaseType, CaseTypeAtom, User
from app.services import change_requests as cr_service
from app.services import formulas

STATUSES = ("active", "retired")
KEY = re.compile(r"[a-z][a-z0-9_]{0,59}")
PREFIX = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:\-]{0,39}")


def default_prefix(key: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "-", key.upper()).strip("-")[:40] or "CASE"


def get(db: Session, ref: str) -> CaseType:
    """A case type by id or key."""
    try:
        ct = db.get(CaseType, uuid.UUID(str(ref)))
    except ValueError:
        ct = db.scalar(select(CaseType).where(CaseType.key == str(ref).lower()))
    if not ct:
        raise not_found(f"Case type {ref!r}")
    return ct


def case_counts(db: Session, ids) -> dict[uuid.UUID, int]:
    ids = list(ids)
    if not ids:
        return {}
    return dict(db.execute(select(CaseRecord.case_type_id, func.count()).where(CaseRecord.case_type_id.in_(ids))
                           .group_by(CaseRecord.case_type_id)).all())


def summary(ct: CaseType | None) -> dict | None:
    if not ct:
        return None
    return {"id": str(ct.id), "key": ct.key, "name": ct.name, "status": ct.status}


def serialize(db: Session, ct: CaseType, count: int | None = None) -> dict:
    from app.services.cases import Atoms, describe_atom  # cases imports this module

    atoms = Atoms(db)
    atoms.load([a.atom_id for a in ct.atoms])
    names = cr_service.user_names(db, [ct.created_by, ct.updated_by])
    items = []
    for a in ct.atoms:
        info = atoms.get(a.atom_id)
        items.append({**describe_atom(info), "required": a.required, "position": a.position})
    return {
        "id": str(ct.id), "key": ct.key, "name": ct.name, "description": ct.description, "id_prefix": ct.id_prefix,
        "status": ct.status, "atoms": items,
        "case_count": case_counts(db, [ct.id]).get(ct.id, 0) if count is None else count,
        "created_at": ct.created_at.isoformat() if ct.created_at else None,
        "created_by_name": names.get(ct.created_by),
        "updated_at": ct.updated_at.isoformat() if ct.updated_at else None,
        "updated_by_name": names.get(ct.updated_by),
    }


def list_case_types(db: Session, q: str | None = None, status: str | None = None) -> list[dict]:
    query = select(CaseType).order_by(func.lower(CaseType.name))
    if status:
        query = query.where(CaseType.status == status)
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.where(CaseType.name.ilike(f"%{escaped}%") | CaseType.key.ilike(f"%{escaped}%"))
    types = list(db.scalars(query))
    counts = case_counts(db, [t.id for t in types])
    return [serialize(db, t, counts.get(t.id, 0)) for t in types]


def _set_atoms(db: Session, ct: CaseType, items: list[dict], errors: list[dict]) -> None:
    from app.services.cases import Atoms

    atoms = Atoms(db)
    current = {a.atom_id for a in ct.atoms}
    chosen: list[tuple[uuid.UUID, bool]] = []
    for i, item in enumerate(items):
        ref = str(item.get("atom") or item.get("atom_id") or "")
        where = f"atoms[{i}]"
        try:
            info = atoms.resolve(ref)
        except AppError as exc:
            errors.append(field_error(where, "unknown_atom", exc.message))
            continue
        if any(aid == info.atom.id for aid, _ in chosen):
            errors.append(field_error(where, "duplicate", f"{info.name} is in the list more than once."))
            continue
        if info.atom.status != "active" and info.atom.id not in current:
            code, why = ("atom_not_published", "is a draft that isn't published yet") if info.atom.status in ("draft", "abandoned") \
                else ("atom_deprecated", "is deprecated")
            errors.append(field_error(where, code, f"{info.name} {why}; it can't be added."))
            continue
        chosen.append((info.atom.id, bool(item.get("required")) and not info.formula))
    if not chosen and not errors:
        errors.append(field_error("atoms", "required", "A case type needs at least one atom."))
    if errors:
        return
    ct.atoms = [CaseTypeAtom(atom_id=aid, required=req, position=pos) for pos, (aid, req) in enumerate(chosen)]


def _check(db: Session, ct: CaseType, errors: list[dict]) -> None:
    if not (ct.name or "").strip():
        errors.append(field_error("name", "required", "Give the case type a name."))
    if not KEY.fullmatch(ct.key or "") or ct.key == "new":
        errors.append(field_error("key", "invalid", "A key is lowercase letters, digits and underscores, starting with a letter."))
    elif db.scalar(select(CaseType.id).where(CaseType.key == ct.key, CaseType.id != ct.id)):
        errors.append(field_error("key", "taken", f"Another case type already uses the key {ct.key!r}."))
    if not PREFIX.fullmatch(ct.id_prefix or ""):
        errors.append(field_error("id_prefix", "invalid", "An id prefix is up to 40 letters, digits, '.', '_', ':' or '-'."))
    if ct.status not in STATUSES:
        errors.append(field_error("status", "invalid", f"Status is one of {', '.join(STATUSES)}."))


def create(db: Session, user: User, body: dict) -> CaseType:
    name = (body.get("name") or "").strip()
    key = (body.get("key") or formulas.ref_name(name) or "").strip()
    ct = CaseType(id=uuid.uuid4(), name=name, key=key, description=body.get("description") or "",
                  id_prefix=(body.get("id_prefix") or default_prefix(key)).strip(), status=body.get("status") or "active",
                  created_by=user.id, updated_by=user.id)
    errors: list[dict] = []
    _check(db, ct, errors)
    _set_atoms(db, ct, body.get("atoms") or [], errors)
    if errors:
        raise ValidationFailed(errors)
    db.add(ct)
    db.flush()
    return ct


def update(db: Session, user: User, ref: str, body: dict) -> CaseType:
    ct = get(db, ref)
    for k in ("name", "key", "description", "id_prefix", "status"):
        if body.get(k) is not None:
            setattr(ct, k, body[k].strip() if k != "description" else body[k])
    errors: list[dict] = []
    _check(db, ct, errors)
    if body.get("atoms") is not None:
        _set_atoms(db, ct, body["atoms"], errors)
    if errors:
        db.rollback()
        raise ValidationFailed(errors)
    ct.updated_by = user.id
    ct.updated_at = func.now()
    db.flush()
    db.refresh(ct)
    return ct


def delete(db: Session, ref: str) -> None:
    ct = get(db, ref)
    n = case_counts(db, [ct.id]).get(ct.id, 0)
    if n:
        raise conflict("case_type_in_use", f"{n} {'case uses' if n == 1 else 'cases use'} this case type. Retire it instead.")
    db.delete(ct)
    db.flush()


def next_case_id(db: Session, ct: CaseType) -> str:
    """The next free PREFIX-0001 style id for a new case of this type."""
    pattern = re.compile(re.escape(ct.id_prefix) + r"-(\d+)")
    used = db.scalars(select(CaseRecord.case_id).where(CaseRecord.case_id.like(ct.id_prefix.replace("%", r"\%").replace("_", r"\_") + "-%")))
    n = max((int(m.group(1)) for c in used if (m := pattern.fullmatch(c))), default=0) + 1
    return f"{ct.id_prefix}-{n:04d}"


def check_usable(ct: CaseType) -> None:
    if ct.status != "active":
        raise bad_request("case_type_retired", f"The {ct.name} case type is retired; new cases can't use it.")
