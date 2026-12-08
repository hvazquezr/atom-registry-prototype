"""Cases: atom values saved under a case id.

A case id groups atom values. The atoms that share a case id make up that case's "form": there is
no form to define first. Saving a value for a new case id starts the case.

  * Each atom takes one kind of value (text, integer, number, date, yes/no or a choice), worked
    out from the atom's own fields (see inputs.py). A value of the wrong kind is refused.
  * Atoms are addressed by id, or by the name they go by after @ in formulas (first_name).
  * An atom with a formula is calculated: its value is worked out from the other atoms in the
    case once every input has a value, and can't be entered directly.
  * Values save directly, with no review. Every change to an entered value writes a revision.
  * A case can be entered against a case type (see case_types.py). Then it takes only the type's
    atoms, and every required atom must have a value. Cases started by saving values under a new
    case id have no type and take any atom.
"""

from __future__ import annotations

import datetime as dt
import re
import uuid

from celpy import celtypes
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import AppError, ValidationFailed, bad_request, conflict, field_error, not_found
from app.models import Atom, AtomRelation, CaseRecord, CaseType, CaseValue, CaseValueRevision, User
from app.services import case_types as type_service
from app.services import change_requests as cr_service
from app.services import expressions, formulas
from app.services.inputs import clean_value, input_settings, input_spec
from app.services.validation import is_empty

CASE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:\-]{0,99}")


def check_case_id(case_id: str) -> str:
    if not CASE_ID.fullmatch(case_id or ""):
        raise bad_request("bad_case_id", "A case id is 1 to 100 letters, digits, '.', '_', ':' or '-', starting with a letter or digit.")
    return case_id


# --- Atoms in a case ---------------------------------------------------------------------


class AtomInfo:
    """What a case needs to know about an atom: its key, the kind of value it takes, its formula."""

    def __init__(self, atom: Atom, settings: dict):
        self.atom = atom
        self.key = formulas.ref_name(atom.values.get("name")) or str(atom.id)
        self.spec = input_spec(atom.values, settings)
        field = settings.get("formula_field")
        self.formula = (atom.values.get(field) or None) if field else None

    @property
    def name(self) -> str:
        return self.atom.values.get("name") or self.key


class Atoms:
    """Caches atoms and their input specs for one request."""

    def __init__(self, db: Session):
        self.db = db
        self.settings = input_settings(db)
        self._by_id: dict[uuid.UUID, AtomInfo] = {}

    def get(self, atom_id: uuid.UUID) -> AtomInfo | None:
        if atom_id not in self._by_id:
            atom = self.db.get(Atom, atom_id)
            if not atom:
                return None
            self._by_id[atom_id] = AtomInfo(atom, self.settings)
        return self._by_id[atom_id]

    def load(self, atom_ids) -> None:
        missing = [i for i in set(atom_ids) if i not in self._by_id]
        if missing:
            for atom in self.db.scalars(select(Atom).where(Atom.id.in_(missing))):
                self._by_id[atom.id] = AtomInfo(atom, self.settings)

    def resolve(self, ref: str) -> AtomInfo:
        """An atom by id or by its @ name. Raises 404/400 when there is no single match."""
        try:
            atom_id = uuid.UUID(ref)
        except ValueError:
            atom_id = None
        if atom_id:
            info = self.get(atom_id)
        else:
            info = None
            matches = formulas._candidates(self.db, ref)  # noqa: SLF001 - same name matching as formulas
            active = [a for a in matches if a.status == "active"] or matches
            if len(active) > 1:
                raise bad_request("ambiguous_atom", f"More than one atom goes by {ref!r}. Use the atom's id.")
            if active:
                info = self.get(active[0].id)
        if not info:
            raise not_found(f"Atom {ref!r}")
        return info


# --- Calculating -------------------------------------------------------------------------


def _calculated_from(db: Session, atoms: Atoms, input_ids: set[uuid.UUID]) -> dict[uuid.UUID, list[AtomRelation]]:
    """Every calculated atom that uses one of these atoms, directly or through other calculated
    atoms, with all of its Calculated from links."""
    rt = formulas.link_type(db)
    if not rt or not input_ids:
        return {}
    out: dict[uuid.UUID, list[AtomRelation]] = {}
    frontier = set(input_ids)
    while frontier:
        sources = set(db.scalars(
            select(AtomRelation.source_atom_id).where(AtomRelation.relation_type_id == rt.id,
                                                      AtomRelation.target_atom_id.in_(frontier))
        )) - set(out)
        if not sources:
            break
        for rel in db.scalars(select(AtomRelation).where(AtomRelation.relation_type_id == rt.id,
                                                         AtomRelation.source_atom_id.in_(sources))):
            out.setdefault(rel.source_atom_id, []).append(rel)
        frontier = sources
    atoms.load(list(out) + [r.target_atom_id for rels in out.values() for r in rels])
    return out


def calculate(db: Session, atoms: Atoms, entered: dict[uuid.UUID, object], now=None) -> tuple[dict, dict]:
    """Work out calculated values from entered ones. Returns ({atom_id: value}, {atom_id: error})."""
    links = _calculated_from(db, atoms, set(entered))
    values = dict(entered)
    out: dict[uuid.UUID, object] = {}
    errors: dict[uuid.UUID, str] = {}
    pending = {aid for aid in links if aid not in entered}
    for _ in range(len(pending) + 1):
        progressed = False
        for aid in sorted(pending, key=str):
            info = atoms.get(aid)
            if not info or not info.formula or info.atom.status != "active":
                pending.discard(aid)
                continue
            rels = links[aid]
            if any(r.target_atom_id not in values for r in rels):
                if any(r.target_atom_id in pending for r in rels):
                    continue  # an input is calculated too and may still be worked out
                pending.discard(aid)
                continue
            pending.discard(aid)
            progressed = True
            try:
                variables = {}
                for r in rels:
                    inp = atoms.get(r.target_atom_id)
                    variables[(r.attributes or {}).get("ref") or inp.key] = expressions.to_cel(
                        values[r.target_atom_id], inp.spec["type"], inp.spec.get("config"))
                result = formulas.evaluate(info.formula, variables, now)
                if info.spec["type"] == "boolean":
                    if not isinstance(result, (celtypes.BoolType, bool)):
                        raise expressions.ExpressionError("type", "the formula must return true or false")
                    value = bool(result)
                else:
                    value = expressions.from_cel(result, info.spec["type"], info.spec.get("config"))
            except expressions.ExpressionError as exc:
                errors[aid] = exc.message
                continue
            value, msgs = clean_value(info.spec, value)
            if msgs:
                errors[aid] = f"the result {value!r} " + "; ".join(msgs)
                continue
            values[aid] = value
            out[aid] = value
        if not progressed or not pending:
            break
    return out, errors


# --- Reading -----------------------------------------------------------------------------


def _rows(db: Session, case_id: str) -> list[CaseValue]:
    return list(db.scalars(select(CaseValue).where(CaseValue.case_id == case_id)
                           .order_by(CaseValue.created_at, CaseValue.id)))


def serialize_value(row: CaseValue, info: AtomInfo, value, names: dict) -> dict:
    return {
        "atom": {"id": str(info.atom.id), "key": info.key, "name": info.name, "status": info.atom.status,
                 "revision": info.atom.revision, "values": info.atom.values},
        "key": info.key,
        "value": value,
        "type": info.spec["answer_type"],
        "input": info.spec,
        "calculated": row.calculated,
        "revision": row.revision,
        "atom_revision": row.atom_revision,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "updated_by": str(row.updated_by) if row.updated_by else None,
        "updated_by_name": names.get(row.updated_by),
    }


def _type_of(db: Session, record: CaseRecord | None) -> CaseType | None:
    return db.get(CaseType, record.case_type_id) if record and record.case_type_id else None


def get_case(db: Session, case_id: str, now=None) -> dict:
    """Every atom with a value in the case. Calculated values are worked out again on read, so
    formulas that use today() or now() stay current. A typed case also lists its type's required
    atoms that have no value yet under `missing`."""
    check_case_id(case_id)
    record = db.get(CaseRecord, case_id)
    rows = _rows(db, case_id)
    if not rows and not record:
        raise not_found(f"Case {case_id!r}")
    ct = _type_of(db, record)
    atoms = Atoms(db)
    atoms.load([r.atom_id for r in rows] + ([a.atom_id for a in ct.atoms] if ct else []))
    if ct:
        # In the case type's order; atoms since taken out of the type go last.
        pos = {a.atom_id: a.position for a in ct.atoms}
        rows.sort(key=lambda r: (pos.get(r.atom_id, len(pos)), r.created_at, atoms.get(r.atom_id).name.lower()))
    else:
        # In the order they were added; values saved together are entered ones first, then by name.
        rows.sort(key=lambda r: (r.created_at, r.calculated, atoms.get(r.atom_id).name.lower()))
    entered = {r.atom_id: r.value for r in rows if not r.calculated}
    calc, calc_errors = calculate(db, atoms, entered, now or dt.datetime.now(dt.UTC))
    names = cr_service.user_names(db, [r.updated_by for r in rows] + [r.created_by for r in rows]
                                  + [record.created_by if record else None])
    in_type = {a.atom_id for a in ct.atoms} if ct else None
    items = []
    for r in rows:
        info = atoms.get(r.atom_id)
        if r.calculated:
            if r.atom_id not in calc:
                continue
            item = serialize_value(r, info, calc[r.atom_id], names)
        else:
            item = serialize_value(r, info, r.value, names)
        if in_type is not None:
            item["in_case_type"] = r.atom_id in in_type
        items.append(item)
    have = {r.atom_id for r in rows}
    missing = [{"atom_id": str(a.atom_id), "key": atoms.get(a.atom_id).key, "name": atoms.get(a.atom_id).name}
               for a in (ct.atoms if ct else []) if a.required and a.atom_id not in have]
    first = min(rows, key=lambda r: r.created_at) if rows else None
    last = max(rows, key=lambda r: r.updated_at) if rows else None
    created_at = record.created_at if record else first.created_at
    return {
        "case_id": case_id,
        "case_type": type_service.summary(ct),
        "values": {i["key"]: i["value"] for i in items},
        "atoms": items,
        "missing": missing,
        "errors": [{"atom_id": str(aid), "key": atoms.get(aid).key, "message": msg} for aid, msg in calc_errors.items()],
        "created_at": created_at.isoformat(),
        "created_by_name": names.get(record.created_by if record and record.created_by else (first.created_by if first else None)),
        "updated_at": (last.updated_at if last else created_at).isoformat(),
        "updated_by_name": names.get(last.updated_by) if last else names.get(record.created_by if record else None),
    }


def describe_atom(info: AtomInfo) -> dict:
    """The kind of value an atom takes in a case, for clients that build inputs."""
    return {"atom_id": str(info.atom.id), "key": info.key, "name": info.name, "status": info.atom.status,
            "description": info.atom.values.get("description") or "", "type": info.spec["answer_type"],
            "input": info.spec, "calculated": bool(info.formula), "formula": info.formula}


def get_value(db: Session, case_id: str, ref: str) -> dict:
    case = get_case(db, case_id)
    info = Atoms(db).resolve(ref)
    for item in case["atoms"]:
        if item["atom"]["id"] == str(info.atom.id):
            return {"case_id": case_id, **item}
    raise not_found(f"A value for {info.name} in case {case_id!r}")


def list_cases(db: Session, q: str | None = None, atom_id: uuid.UUID | None = None,
               page: int = 1, page_size: int = 25, case_type: str | None = None) -> dict:
    """Cases newest first, with their case type and how many atoms each has. `case_type` is a case
    type's key or id, or "none" for cases without a type."""
    agg = select(
        CaseValue.case_id,
        func.count(CaseValue.id).label("atom_count"),
        func.max(CaseValue.updated_at).label("updated_at"),
        func.bool_or(CaseValue.atom_id == atom_id).label("has_atom") if atom_id else func.bool_or(True).label("has_atom"),
    ).group_by(CaseValue.case_id).subquery()
    updated = func.coalesce(agg.c.updated_at, CaseRecord.updated_at)
    query = (select(CaseRecord.case_id, CaseRecord.case_type_id, CaseRecord.created_at,
                    func.coalesce(agg.c.atom_count, 0).label("atom_count"), updated.label("updated_at"))
             .outerjoin(agg, agg.c.case_id == CaseRecord.case_id))
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.where(CaseRecord.case_id.ilike(f"%{escaped}%"))
    if atom_id:
        query = query.where(agg.c.has_atom.is_(True))
    if case_type:
        if case_type == "none":
            query = query.where(CaseRecord.case_type_id.is_(None))
        else:
            query = query.where(CaseRecord.case_type_id == type_service.get(db, case_type).id)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    page, page_size = max(page, 1), min(max(page_size, 1), 100)
    rows = db.execute(query.order_by(updated.desc(), CaseRecord.case_id)
                      .offset((page - 1) * page_size).limit(page_size)).all()
    types = {t.id: t for t in db.scalars(select(CaseType).where(CaseType.id.in_({r.case_type_id for r in rows} - {None})))}
    return {
        "items": [{"case_id": r.case_id, "case_type": type_service.summary(types.get(r.case_type_id)),
                   "atom_count": r.atom_count, "created_at": r.created_at.isoformat(),
                   "updated_at": r.updated_at.isoformat()} for r in rows],
        "total": total, "page": page, "page_size": page_size,
    }


def history(db: Session, case_id: str) -> list[dict]:
    check_case_id(case_id)
    revs = list(db.scalars(select(CaseValueRevision).where(CaseValueRevision.case_id == case_id)
                           .order_by(CaseValueRevision.changed_at.desc(), CaseValueRevision.revision.desc())))
    atoms = Atoms(db)
    atoms.load([r.atom_id for r in revs])
    names = cr_service.user_names(db, [r.changed_by for r in revs])
    out = []
    for r in revs:
        info = atoms.get(r.atom_id)
        out.append({
            "atom_id": str(r.atom_id), "key": info.key if info else None, "atom_name": info.name if info else None,
            "revision": r.revision, "value": r.value, "cleared": r.value is None,
            "changed_by": str(r.changed_by) if r.changed_by else None, "changed_by_name": names.get(r.changed_by),
            "changed_at": r.changed_at.isoformat(),
        })
    return out


# --- Saving ------------------------------------------------------------------------------


def save(db: Session, user: User, case_id: str, values: dict, now=None, case_type: CaseType | None = None) -> dict:
    """Set (or with null, clear) atom values in a case, then work out calculated values again.

    A new case id starts a case: of `case_type` when one is given (see create), otherwise without a
    type. Every problem is reported together and nothing is saved if there is one.
    """
    check_case_id(case_id)
    if not isinstance(values, dict) or (not values and case_type is None):
        raise bad_request("no_values", "Send at least one value, keyed by atom id or atom name.")
    record = db.get(CaseRecord, case_id, with_for_update=True)
    ct = case_type or _type_of(db, record)
    type_atoms = {a.atom_id: a for a in ct.atoms} if ct else None
    atoms = Atoms(db)
    errors: list[dict] = []
    changes: dict[uuid.UUID, object] = {}
    for ref, value in values.items():
        try:
            info = atoms.resolve(str(ref))
        except AppError as exc:
            errors.append(field_error(str(ref), "unknown_atom", exc.message))
            continue
        if info.atom.id in changes:
            errors.append(field_error(str(ref), "duplicate", f"{info.name} is sent more than once."))
            continue
        if type_atoms is not None and info.atom.id not in type_atoms and not is_empty(value):
            errors.append(field_error(str(ref), "not_in_case_type", f"{info.name} isn't one of the {ct.name} case type's atoms."))
            continue
        if info.formula:
            errors.append(field_error(str(ref), "read_only", f"{info.name} is calculated from its formula and can't be entered."))
            continue
        if is_empty(value):
            changes[info.atom.id] = None
            continue
        if info.atom.status != "active":
            code, why = ("atom_not_published", "is a draft that isn't published yet") if info.atom.status in ("draft", "abandoned") \
                else ("atom_deprecated", "is deprecated")
            errors.append(field_error(str(ref), code, f"{info.name} {why}; it can't take new values."))
            continue
        clean, msgs = clean_value(info.spec, value)
        if msgs:
            errors.append(field_error(str(ref), "invalid", f"{info.name} " + "; ".join(msgs) + "."))
            continue
        changes[info.atom.id] = clean
    if errors:
        raise ValidationFailed(errors)

    rows = {r.atom_id: r for r in db.scalars(
        select(CaseValue).where(CaseValue.case_id == case_id).with_for_update())}
    atoms.load(rows)
    entered = {aid: r.value for aid, r in rows.items() if not r.calculated}
    for aid, v in changes.items():
        if v is None:
            entered.pop(aid, None)
        else:
            entered[aid] = v
    if not entered and not rows and not ct:
        raise bad_request("no_values", "A new case needs at least one value.")
    if ct:
        atoms.load(type_atoms)
        missing = [a for a in ct.atoms if a.required and a.atom_id not in entered
                   and atoms.get(a.atom_id).atom.status == "active" and not atoms.get(a.atom_id).formula]
        if missing:
            raise ValidationFailed([
                field_error(atoms.get(a.atom_id).key, "required", f"{atoms.get(a.atom_id).name} is required in a {ct.name} case.")
                for a in missing
            ])
    calc, calc_errors = calculate(db, atoms, entered, now or dt.datetime.now(dt.UTC))
    if type_atoms is not None:
        # A typed case keeps only the calculated atoms that are in its type.
        calc_errors = {aid: msg for aid, msg in calc_errors.items() if aid in type_atoms}
        calc = {aid: v for aid, v in calc.items() if aid in type_atoms}
    if calc_errors:
        raise ValidationFailed([
            field_error(atoms.get(aid).key, "calculation_failed", f"{atoms.get(aid).name} could not be calculated: {msg}")
            for aid, msg in calc_errors.items()
        ])

    def put(aid: uuid.UUID, value, calculated: bool) -> None:
        info = atoms.get(aid)
        row = rows.get(aid)
        if row is None:
            # A value cleared earlier carries on from its last revision.
            last = db.scalar(select(func.max(CaseValueRevision.revision)).where(
                CaseValueRevision.case_id == case_id, CaseValueRevision.atom_id == aid)) or 0
            row = CaseValue(case_id=case_id, atom_id=aid, value=value, calculated=calculated, revision=last + 1,
                            atom_revision=info.atom.revision, created_by=user.id, updated_by=user.id)
            db.add(row)
            rows[aid] = row
        elif row.value == value and row.calculated == calculated:
            return
        else:
            row.value, row.calculated = value, calculated
            row.revision += 1
            row.atom_revision = info.atom.revision
            row.updated_by = user.id
        if not calculated:
            db.add(CaseValueRevision(case_id=case_id, atom_id=aid, revision=row.revision, value=value, changed_by=user.id))

    for aid, v in changes.items():
        if v is not None:
            put(aid, v, False)
        elif aid in rows and not rows[aid].calculated:
            row = rows.pop(aid)
            db.add(CaseValueRevision(case_id=case_id, atom_id=aid, revision=row.revision + 1, value=None, changed_by=user.id))
            db.delete(row)
    for aid, v in calc.items():
        put(aid, v, True)
    for aid in [aid for aid, r in rows.items() if r.calculated and aid not in calc]:
        db.delete(rows.pop(aid))
    if record is None:
        record = CaseRecord(case_id=case_id, case_type_id=ct.id if ct else None, created_by=user.id)
        db.add(record)
    else:
        record.updated_at = func.now()
    db.flush()
    if not rows and not ct:
        # An untyped case is only its values: clearing the last one removes it.
        db.delete(record)
        db.flush()
        return {"case_id": case_id, "case_type": None, "values": {}, "atoms": [], "missing": [], "errors": [], "deleted": True}
    return get_case(db, case_id, now)


def create(db: Session, user: User, case_type_ref: str, values: dict, case_id: str | None = None, now=None) -> dict:
    """Start a case of a case type: its values must be the type's atoms, with every required one."""
    ct = type_service.get(db, case_type_ref)
    type_service.check_usable(ct)
    if case_id:
        check_case_id(case_id)
        if db.get(CaseRecord, case_id) or db.scalar(select(CaseValue.id).where(CaseValue.case_id == case_id).limit(1)):
            raise conflict("case_exists", f"There is already a case {case_id!r}.")
    else:
        case_id = type_service.next_case_id(db, ct)
    return save(db, user, case_id, values or {}, now, case_type=ct)


def cases_for_atom(db: Session, atom_id: uuid.UUID) -> int:
    return db.scalar(select(func.count()).select_from(CaseValue).where(CaseValue.atom_id == atom_id)) or 0

