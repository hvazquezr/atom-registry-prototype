import datetime as dt

import pytest

from tests.conftest import approve
from tests.test_formulas import AGE


@pytest.fixture
def person(typed, make_atom):
    first = make_atom({"name": "First name", "data_type": "string", "max_length": 20})
    last = make_atom({"name": "Last name", "data_type": "string"})
    married = make_atom({"name": "Married", "data_type": "boolean"})
    income = make_atom({"name": "Income", "data_type": "decimal"})
    dob = make_atom({"name": "Date of birth", "data_type": "date"})
    age = make_atom({"name": "Age", "data_type": "integer", "formula": AGE})
    full = make_atom({"name": "Full name", "data_type": "string", "formula": '@first_name + " " + @last_name'})
    return {"first": first, "last": last, "married": married, "income": income, "dob": dob, "age": age, "full": full}


def test_save_values_with_a_case_id_and_get_them_back(person, cases):
    born = dt.date.today().replace(year=dt.date.today().year - 40)
    r = cases.post("/api/v1/cases/CASE-1/atoms", json={"values": {
        "first_name": "Ada", person["dob"]["id"]: born.isoformat(), "married": "yes"}})
    assert r.status_code == 200, r.text
    case = r.json()
    # Calculated on save: Age has its input, Full name doesn't have Last name yet.
    assert case["values"] == {"first_name": "Ada", "date_of_birth": born.isoformat(), "married": True, "age": 40}
    by_key = {a["key"]: a for a in case["atoms"]}
    assert by_key["age"]["calculated"] and not by_key["first_name"]["calculated"]
    assert by_key["first_name"]["atom"]["id"] == person["first"]["id"] and by_key["first_name"]["type"] == "text"
    assert by_key["first_name"]["updated_by_name"] == "Casey Cases"

    r = cases.put(f"/api/v1/cases/CASE-1/atoms/{person['last']['id']}", json={"value": "Lovelace"})
    assert r.status_code == 200, r.text
    assert r.json()["values"]["full_name"] == "Ada Lovelace"

    # The endpoint that returns every atom in the case.
    r = cases.get("/api/v1/cases/CASE-1/atoms")
    assert r.status_code == 200
    assert [a["key"] for a in r.json()["atoms"]] == ["date_of_birth", "first_name", "married", "age", "last_name", "full_name"]

    one = cases.get("/api/v1/cases/CASE-1/atoms/last_name").json()
    assert one["value"] == "Lovelace" and one["case_id"] == "CASE-1"

    # Another case is separate.
    cases.post("/api/v1/cases/CASE-2/atoms", json={"values": {"first_name": "Alan"}})
    assert cases.get("/api/v1/cases/CASE-2/atoms").json()["values"] == {"first_name": "Alan"}
    listing = cases.get("/api/v1/cases").json()
    assert listing["total"] == 2 and {c["case_id"] for c in listing["items"]} == {"CASE-1", "CASE-2"}
    assert cases.get("/api/v1/cases", params={"q": "2"}).json()["total"] == 1
    assert cases.get("/api/v1/cases", params={"atom_id": person["last"]["id"]}).json()["items"][0]["case_id"] == "CASE-1"


def test_bad_values_are_refused_together(person, cases):
    r = cases.post("/api/v1/cases/C1/atoms", json={"values": {
        "first_name": "x" * 30, "income": "lots", "nobody": 1, "age": 3}})
    assert r.status_code == 422
    codes = {e["field"]: e["code"] for e in r.json()["error"]["details"]}
    assert codes == {"first_name": "invalid", "income": "invalid", "nobody": "unknown_atom", "age": "read_only"}
    assert cases.get("/api/v1/cases/C1/atoms").status_code == 404

    assert cases.post("/api/v1/cases/bad id/atoms", json={"values": {"first_name": "A"}}).status_code == 400


def test_clearing_values_and_history(person, cases):
    cases.post("/api/v1/cases/C1/atoms", json={"values": {"first_name": "Ada", "last_name": "Byron"}})
    cases.post("/api/v1/cases/C1/atoms", json={"values": {"last_name": "Lovelace"}})
    assert cases.get("/api/v1/cases/C1/atoms").json()["values"]["full_name"] == "Ada Lovelace"

    # Clearing an input clears what's calculated from it.
    assert cases.delete("/api/v1/cases/C1/atoms/last_name").status_code == 204
    assert cases.get("/api/v1/cases/C1/atoms").json()["values"] == {"first_name": "Ada"}
    assert cases.delete("/api/v1/cases/C1/atoms/last_name").status_code == 404

    hist = cases.get("/api/v1/cases/C1/history").json()
    assert [(h["key"], h["revision"], h["value"]) for h in hist if h["key"] == "last_name"] == [
        ("last_name", 3, None), ("last_name", 2, "Lovelace"), ("last_name", 1, "Byron")]

    # Clearing the last value removes the case.
    cases.post("/api/v1/cases/C1/atoms", json={"values": {"first_name": None}})
    assert cases.get("/api/v1/cases/C1/atoms").status_code == 404


def test_scopes(person, editor, cases):
    assert editor.get("/api/v1/cases").status_code == 403
    assert editor.post("/api/v1/cases/C1/atoms", json={"values": {"first_name": "A"}}).status_code == 403
    tok = cases.post("/internal/tokens", json={"name": "ro", "scopes": ["cases:read"]}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    assert cases.client.get("/api/v1/cases", headers=h).status_code == 200
    assert cases.client.post("/api/v1/cases/C1/atoms", headers=h, json={"values": {"first_name": "A"}}).status_code == 403


def test_deprecated_atoms_take_no_new_values(person, editor, reviewer, cases):
    cases.post("/api/v1/cases/C1/atoms", json={"values": {"income": 10}})
    cr = editor.post(f"/api/v1/atoms/{person['income']['id']}/deprecate", json={})
    assert cr.status_code == 202, cr.text
    approve(reviewer, cr.json())
    assert cases.get("/api/v1/cases/C1/atoms").json()["values"] == {"income": 10}
    r = cases.post("/api/v1/cases/C2/atoms", json={"values": {person["income"]["id"]: 5}})
    assert r.status_code == 422 and r.json()["error"]["details"][0]["code"] == "atom_deprecated"


def test_calculation_failures_block_the_save(typed, make_atom, cases):
    make_atom({"name": "Weight"})
    make_atom({"name": "Height"})
    make_atom({"name": "BMI", "formula": "double(@weight) / (double(@height) * double(@height))"})
    make_atom({"name": "Heavy", "formula": 'double(@bmi) > 25.0 ? "yes" : "no"'})
    r = cases.post("/api/v1/cases/B1/atoms", json={"values": {"weight": "90", "height": "2"}})
    assert r.status_code == 200, r.text
    assert r.json()["values"]["bmi"] == "22.5" and r.json()["values"]["heavy"] == "no"

    r = cases.post("/api/v1/cases/B2/atoms", json={"values": {"weight": "heavy", "height": "2"}})
    assert r.status_code == 422 and r.json()["error"]["details"][0]["code"] == "calculation_failed"
