import pytest

from tests.conftest import approve
from tests.test_cases import person  # noqa: F401 - fixture


@pytest.fixture
def intake(person, cases):  # noqa: F811
    r = cases.post("/api/v1/case-types", json={
        "name": "Patient intake", "description": "First visit",
        "atoms": [{"atom": "first_name", "required": True}, {"atom": "last_name", "required": True},
                  {"atom": person["married"]["id"]}, {"atom": "full_name", "required": True}]})
    assert r.status_code == 201, r.text
    return r.json()


def test_create_and_read_a_case_type(intake, cases):
    assert intake["key"] == "patient_intake" and intake["id_prefix"] == "PATIENT-INTAKE"
    assert [(a["key"], a["required"], a["calculated"]) for a in intake["atoms"]] == [
        ("first_name", True, False), ("last_name", True, False), ("married", False, False), ("full_name", False, True)]
    assert intake["case_count"] == 0 and intake["status"] == "active"
    assert cases.get("/api/v1/case-types/patient_intake").json()["id"] == intake["id"]
    assert cases.get(f"/api/v1/case-types/{intake['id']}").json()["key"] == "patient_intake"
    assert [t["key"] for t in cases.get("/api/v1/case-types").json()] == ["patient_intake"]
    assert cases.get("/api/v1/case-types", params={"q": "nothing"}).json() == []


def test_case_type_problems_come_back_together(person, cases):  # noqa: F811
    r = cases.post("/api/v1/case-types", json={"name": " ", "key": "Bad Key", "atoms": [
        {"atom": "first_name"}, {"atom": "first_name"}, {"atom": "nobody"}]})
    assert r.status_code == 422
    codes = {e["field"]: e["code"] for e in r.json()["error"]["details"]}
    assert codes == {"name": "required", "key": "invalid", "atoms[1]": "duplicate", "atoms[2]": "unknown_atom"}
    assert cases.post("/api/v1/case-types", json={"name": "Empty", "atoms": []}).status_code == 422


def test_start_a_case_of_a_type(intake, person, cases):  # noqa: F811
    r = cases.post("/api/v1/cases", json={"case_type": "patient_intake",
                                          "values": {"first_name": "Ada", "last_name": "Lovelace", "married": True}})
    assert r.status_code == 201, r.text
    case = r.json()
    assert case["case_id"] == "PATIENT-INTAKE-0001"
    assert case["case_type"]["key"] == "patient_intake" and case["missing"] == []
    # In the type's order, with the calculated atom worked out.
    assert [a["key"] for a in case["atoms"]] == ["first_name", "last_name", "married", "full_name"]
    assert case["values"]["full_name"] == "Ada Lovelace"

    # The next one gets the next id; an id can be given too, but not a taken one.
    r = cases.post("/api/v1/cases", json={"case_type": intake["id"], "values": {"first_name": "A", "last_name": "B"}})
    assert r.json()["case_id"] == "PATIENT-INTAKE-0002"
    r = cases.post("/api/v1/cases", json={"case_type": "patient_intake", "case_id": "P-9", "values": {"first_name": "A", "last_name": "B"}})
    assert r.status_code == 201 and r.json()["case_id"] == "P-9"
    r = cases.post("/api/v1/cases", json={"case_type": "patient_intake", "case_id": "P-9", "values": {"first_name": "A", "last_name": "B"}})
    assert r.status_code == 409

    # GET case atoms still works, and the list shows the type and filters by it.
    got = cases.get("/api/v1/cases/PATIENT-INTAKE-0001/atoms").json()
    assert got["values"] == case["values"] and got["case_type"]["name"] == "Patient intake"
    cases.post("/api/v1/cases/LOOSE-1/atoms", json={"values": {"income": 5}})
    listing = cases.get("/api/v1/cases").json()
    assert listing["total"] == 4
    assert {c["case_id"]: (c["case_type"] or {}).get("key") for c in listing["items"]}["LOOSE-1"] is None
    assert cases.get("/api/v1/cases", params={"case_type": "patient_intake"}).json()["total"] == 3
    assert [c["case_id"] for c in cases.get("/api/v1/cases", params={"case_type": "none"}).json()["items"]] == ["LOOSE-1"]
    assert cases.get("/api/v1/case-types/patient_intake").json()["case_count"] == 3


def test_typed_cases_take_only_their_atoms_and_need_required_ones(intake, person, cases):  # noqa: F811
    r = cases.post("/api/v1/cases", json={"case_type": "patient_intake", "values": {"first_name": "Ada", "income": 3}})
    assert r.status_code == 422
    codes = {e["field"]: e["code"] for e in r.json()["error"]["details"]}
    assert codes == {"income": "not_in_case_type"}
    r = cases.post("/api/v1/cases", json={"case_type": "patient_intake", "values": {"first_name": "Ada"}})
    assert r.status_code == 422
    assert [(e["field"], e["code"]) for e in r.json()["error"]["details"]] == [("last_name", "required")]
    assert cases.get("/api/v1/cases").json()["total"] == 0

    cid = cases.post("/api/v1/cases", json={"case_type": "patient_intake",
                                            "values": {"first_name": "Ada", "last_name": "L"}}).json()["case_id"]
    # Saving into the case later follows the same rules.
    assert cases.post(f"/api/v1/cases/{cid}/atoms", json={"values": {"income": 1}}).json()["error"]["details"][0]["code"] == "not_in_case_type"
    assert cases.delete(f"/api/v1/cases/{cid}/atoms/last_name").status_code == 422
    assert cases.put(f"/api/v1/cases/{cid}/atoms/married", json={"value": False}).status_code == 200
    assert cases.delete(f"/api/v1/cases/{cid}/atoms/married").status_code == 204


def test_changing_and_retiring_a_case_type(intake, person, cases):  # noqa: F811
    cid = cases.post("/api/v1/cases", json={"case_type": "patient_intake", "values": {
        "first_name": "Ada", "last_name": "L", "married": True}}).json()["case_id"]
    # Take Married out and make it optional to have a last name.
    r = cases.patch("/api/v1/case-types/patient_intake", json={"name": "Intake", "atoms": [
        {"atom": "first_name", "required": True}, {"atom": "last_name"}]})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Intake" and [a["key"] for a in r.json()["atoms"]] == ["first_name", "last_name"]
    case = cases.get(f"/api/v1/cases/{cid}/atoms").json()
    # The value already entered stays, marked as no longer in the type; it can be cleared but not set.
    married = next(a for a in case["atoms"] if a["key"] == "married")
    assert married["in_case_type"] is False and married["value"] is True
    assert cases.put(f"/api/v1/cases/{cid}/atoms/married", json={"value": False}).status_code == 422
    assert cases.delete(f"/api/v1/cases/{cid}/atoms/married").status_code == 204
    assert cases.delete(f"/api/v1/cases/{cid}/atoms/last_name").status_code == 204

    # A type in use can't be deleted; retired, it starts no new cases.
    assert cases.delete("/api/v1/case-types/patient_intake").status_code == 409
    assert cases.patch("/api/v1/case-types/patient_intake", json={"status": "retired"}).json()["status"] == "retired"
    r = cases.post("/api/v1/cases", json={"case_type": "patient_intake", "values": {"first_name": "B"}})
    assert r.status_code == 400 and r.json()["error"]["code"] == "case_type_retired"
    assert cases.post(f"/api/v1/cases/{cid}/atoms", json={"values": {"first_name": "Ada B"}}).status_code == 200

    other = cases.post("/api/v1/case-types", json={"name": "Spare", "atoms": [{"atom": "income"}]}).json()
    assert cases.delete(f"/api/v1/case-types/{other['key']}").status_code == 204
    assert cases.get("/api/v1/case-types/spare").status_code == 404


def test_a_typed_case_with_no_required_atoms_can_be_started_empty(person, cases):  # noqa: F811
    cases.post("/api/v1/case-types", json={"name": "Notes", "id_prefix": "N", "atoms": [{"atom": "income"}]})
    r = cases.post("/api/v1/cases", json={"case_type": "notes"})
    assert r.status_code == 201, r.text
    assert r.json()["case_id"] == "N-0001" and r.json()["atoms"] == []
    assert cases.get("/api/v1/cases/N-0001/atoms").status_code == 200


def test_case_type_scopes(person, editor, cases):  # noqa: F811
    assert editor.get("/api/v1/case-types").status_code == 403
    tok = cases.post("/internal/tokens", json={"name": "ro", "scopes": ["cases:read"]}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    assert cases.client.get("/api/v1/case-types", headers=h).status_code == 200
    assert cases.client.post("/api/v1/case-types", headers=h, json={"name": "X", "atoms": [{"atom": "income"}]}).status_code == 403


def test_deprecated_atoms_cant_be_added_to_a_type(person, editor, reviewer, cases):  # noqa: F811
    cr = editor.post(f"/api/v1/atoms/{person['income']['id']}/deprecate", json={})
    approve(reviewer, cr.json())
    r = cases.post("/api/v1/case-types", json={"name": "Money", "atoms": [{"atom": person["income"]["id"]}]})
    assert r.status_code == 422 and r.json()["error"]["details"][0]["code"] == "atom_deprecated"
