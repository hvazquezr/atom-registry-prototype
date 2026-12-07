"""How atom values become inputs.

Each atom takes a value of one type (text, integer, number, date, yes/no or a choice), with rules,
derived from the atom's own fields. Admins choose which atom fields decide this. The setting is
stored under its original key, form_inputs, so existing settings carry over.
"""

from __future__ import annotations

import datetime as dt

import re2
from sqlalchemy.orm import Session

from app.errors import ValidationFailed, field_error
from app.models import AppSetting
from app.services.fields import KEY_PATTERN, check_config
from app.services.validation import validate_value

ANSWER_TYPES = ("text", "integer", "number", "date", "boolean", "choice", "multiple_choice")

INPUT_SETTINGS_KEY = "form_inputs"
DEFAULT_INPUT_SETTINGS = {
    # An atom field whose value says what kind of answer the atom takes, and how its values map
    # to answer types. Atoms without a mapped value use default_type.
    "type_field": "data_type",
    "type_map": {"string": "text", "integer": "integer", "decimal": "number", "date": "date", "boolean": "boolean"},
    "default_type": "text",
    # Atom fields that hold answer rules. Leave empty when the registry has no such field.
    "min_length_field": None,
    "max_length_field": "max_length",
    "min_field": None,
    "max_field": None,
    "regex_field": None,
    # A list field holding the allowed answers. When set and non-empty, the atom becomes a choice.
    "choices_field": None,
    # A text field holding the atom's answer formula (see formulas.py). Atoms with one are calculated in cases.
    "formula_field": "formula",
}
_SETTING_FIELDS = ("type_field", "min_length_field", "max_length_field", "min_field", "max_field", "regex_field", "choices_field",
                   "formula_field")


def input_settings(db: Session) -> dict:
    row = db.get(AppSetting, INPUT_SETTINGS_KEY)
    return DEFAULT_INPUT_SETTINGS | (row.value if row else {})


def save_input_settings(db: Session, data: dict) -> dict:
    merged = input_settings(db) | {k: v for k, v in data.items() if k in DEFAULT_INPUT_SETTINGS}
    errors = []
    for k in _SETTING_FIELDS:
        v = merged.get(k)
        if v in ("", None):
            merged[k] = None
        elif not isinstance(v, str) or not KEY_PATTERN.fullmatch(v):
            errors.append(field_error(k, "invalid", "Use a field key (lowercase letters, digits and _)."))
    if merged.get("default_type") not in ANSWER_TYPES or merged["default_type"] in ("choice", "multiple_choice"):
        errors.append(field_error("default_type", "invalid", "Default type must be text, integer, number, date or boolean."))
    tm = merged.get("type_map")
    if not isinstance(tm, dict) or any(not isinstance(k, str) or v not in ANSWER_TYPES for k, v in tm.items()):
        errors.append(field_error("type_map", "invalid", f"Each value must map to one of {', '.join(ANSWER_TYPES)}."))
    if errors:
        raise ValidationFailed(errors)
    row = db.get(AppSetting, INPUT_SETTINGS_KEY)
    if not row:
        row = AppSetting(key=INPUT_SETTINGS_KEY, value={})
        db.add(row)
    row.value = merged
    db.flush()
    return merged


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def input_spec(values: dict, settings: dict) -> dict:
    """Derive the kind of value an atom takes from the atom's own values."""

    def val(setting):
        key = settings.get(setting)
        return values.get(key) if key else None

    raw_type = val("type_field")
    answer_type = (settings.get("type_map") or {}).get(str(raw_type)) if raw_type is not None else None
    answer_type = answer_type or settings.get("default_type") or "text"
    choices = val("choices_field")
    if isinstance(choices, list) and choices and answer_type not in ("choice", "multiple_choice"):
        answer_type = "choice"

    config: dict = {}
    if answer_type in ("choice", "multiple_choice"):
        items = [str(c) for c in choices] if isinstance(choices, list) else []
        config = {"choices": [{"value": c, "label": c} for c in dict.fromkeys(items)] or [{"value": "yes", "label": "Yes"}]}
        if answer_type == "multiple_choice":
            config["multiple"] = True
        return {"type": "options", "answer_type": answer_type, "config": config}
    if answer_type == "text":
        lo, hi = _num(val("min_length_field")), _num(val("max_length_field"))
        if lo is not None and lo >= 0:
            config["min_length"] = int(lo)
        if hi is not None and hi >= 0:
            config["max_length"] = int(hi)
        regex = val("regex_field")
        if isinstance(regex, str) and regex:
            try:
                re2.compile(regex)
                config["regex"] = regex
            except re2.error:
                pass
    elif answer_type in ("integer", "number"):
        lo, hi = _num(val("min_field")), _num(val("max_field"))
        if lo is not None:
            config["min"] = lo
        if hi is not None:
            config["max"] = hi
        if answer_type == "integer":
            config["integer_only"] = True
    elif answer_type == "date":
        for k, setting in (("min", "min_field"), ("max", "max_field")):
            v = val(setting)
            if isinstance(v, str):
                try:
                    dt.date.fromisoformat(v)
                    config[k] = v
                except ValueError:
                    pass
    field_type = {"integer": "number"}.get(answer_type, answer_type)
    if field_type != "boolean" and check_config(field_type, config):
        config = {"integer_only": True} if answer_type == "integer" else {}
    return {"type": field_type, "answer_type": answer_type, "config": config}


def clean_value(spec: dict, value) -> tuple[object, list[str]]:
    if spec["type"] == "boolean":
        if isinstance(value, bool):
            return value, []
        if isinstance(value, str) and value.lower() in ("true", "false", "yes", "no"):
            return value.lower() in ("true", "yes"), []
        return value, ["must be true or false"]
    try:
        return validate_value({"type": spec["type"], "config": spec.get("config") or {}}, value)
    except ValueError as exc:
        return value, [str(exc)]
