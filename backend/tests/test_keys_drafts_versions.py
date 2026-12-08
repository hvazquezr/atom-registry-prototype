"""Permanent entity.property keys, draft atoms published on approval, and readable versions."""

from tests.conftest import approve


def _propose(editor, key, values, expect=202):
    r = editor.post("/api/v1/atoms", json={"key": key, "values": values})
    assert r.status_code == expect, r.text
    return r.json()


def test_a_proposed_atom_is_a_draft_under_its_key_until_approved(typed, editor, reviewer):
    cr = _propose(editor, "party.org_name", {"name": "Organization name", "data_type": "string"})
    assert cr["atom_key"] == "party.org_name" and cr["atom_status"] == "draft" and cr["atom_id"]

    # The draft can be looked up by key at once, but isn't in the default (published) search.
    draft = editor.get("/api/v1/atoms/party.org_name")
    assert draft.status_code == 200
    assert draft.json()["status"] == "draft" and draft.json()["version"] is None and draft.json()["revision"] == 0
    assert editor.get("/api/v1/atoms").json()["total"] == 0
    assert [a["key"] for a in editor.get("/api/v1/atoms", params={"status": "draft"}).json()["items"]] == ["party.org_name"]
    assert editor.get("/api/v1/atoms", params={"keys": "party.org_name", "status": "all"}).json()["total"] == 1
    # No published versions yet.
    assert editor.get("/api/v1/atoms/party.org_name/versions").json() == []
    assert editor.get("/api/v1/atoms/party.org_name@1").status_code == 404

    # Editing the proposal edits the draft.
    r = editor.patch(f"/api/v1/change-requests/{cr['id']}", json={"values": {"name": "Organisation name", "data_type": "string"}})
    assert r.status_code == 200, r.text
    assert editor.get("/api/v1/atoms/party.org_name").json()["values"]["name"] == "Organisation name"
    # A draft can't get a second change request on top.
    assert editor.patch("/api/v1/atoms/party.org_name", json={"values": {"name": "X"}}).json()["error"]["code"] == "draft"

    # Approving publishes it as version 1.
    atom = approve(reviewer, cr).json()["atom"]
    assert atom["status"] == "active" and atom["version"] == 1 and atom["key"] == "party.org_name"
    assert editor.get("/api/v1/atoms").json()["items"][0]["key"] == "party.org_name"


def test_keys_are_checked_and_never_reused(typed, editor, reviewer):
    r = editor.post("/api/v1/atoms", json={"key": "OrgName", "values": {"name": "Org"}})
    assert r.status_code == 422 and r.json()["error"]["details"][0] == {
        "field": "key", "code": "invalid", "message": r.json()["error"]["details"][0]["message"]}
    cr = _propose(editor, "party.org_name", {"name": "Org"})
    assert editor.post("/api/v1/atoms", json={"key": "party.org_name", "values": {"name": "Other"}}).json()["error"]["details"][0]["code"] == "taken"

    # A rejected draft is abandoned, and its key stays taken.
    r = reviewer.post(f"/internal/change-requests/{cr['id']}/reject", json={"comment": "use party.legal_name"})
    assert r.status_code == 200
    assert editor.get("/api/v1/atoms/party.org_name").json()["status"] == "abandoned"
    assert editor.post("/api/v1/atoms", json={"key": "party.org_name", "values": {"name": "Org"}}).status_code == 422
    assert editor.patch("/api/v1/atoms/party.org_name", json={"values": {"name": "X"}}).json()["error"]["code"] == "abandoned"

    # Withdrawing does the same.
    cr = _propose(editor, "party.legal_name", {"name": "Legal name"})
    editor.post(f"/api/v1/change-requests/{cr['id']}/withdraw")
    assert editor.get("/api/v1/atoms/party.legal_name").json()["status"] == "abandoned"

    # Without a key, one is made from the name, unique.
    a = _propose(editor, None, {"name": "Twin"})
    b = _propose(editor, None, {"name": "Twin"})
    assert (a["atom_key"], b["atom_key"]) == ("atom.twin", "atom.twin_2")


def test_versions_can_be_read_and_the_latest_is_the_default(typed, editor, reviewer):
    cr = _propose(editor, "well.proposed_depth", {"name": "Proposed depth", "data_type": "decimal", "description": "Feet"})
    approve(reviewer, cr)
    cr = editor.patch("/api/v1/atoms/well.proposed_depth", json={"values": {"description": "Decimal depth in feet"}})
    approve(reviewer, cr.json())

    latest = editor.get("/api/v1/atoms/well.proposed_depth")
    assert latest.json()["version"] == 2 and latest.json()["values"]["description"] == "Decimal depth in feet"
    assert latest.headers["ETag"] == '"2"'

    v1 = editor.get("/api/v1/atoms/well.proposed_depth", params={"version": 1}).json()
    assert v1["version"] == 1 and v1["latest_version"] == 2 and v1["values"]["description"] == "Feet"
    assert editor.get("/api/v1/atoms/well.proposed_depth@1").json() == v1
    assert editor.get("/api/v1/atoms/well.proposed_depth/versions/1").json() == v1
    assert [v["version"] for v in editor.get("/api/v1/atoms/well.proposed_depth/versions").json()] == [2, 1]
    assert editor.get("/api/v1/atoms/well.proposed_depth@3").status_code == 404
    assert editor.get("/api/v1/atoms/well.proposed_depth@x").status_code == 400
    # The id still works everywhere the key does.
    assert editor.get(f"/api/v1/atoms/{latest.json()['id']}@1").json()["version"] == 1


def test_a_change_of_value_type_needs_a_new_key(typed, editor, reviewer):
    approve(reviewer, _propose(editor, "well.proposed_depth", {"name": "Proposed depth", "data_type": "decimal"}))
    r = editor.patch("/api/v1/atoms/well.proposed_depth", json={"values": {"data_type": "string"}})
    assert r.status_code == 422
    err = r.json()["error"]["details"][0]
    assert err["code"] == "incompatible_change" and "new key" in err["message"]
    # A compatible change is fine.
    assert editor.patch("/api/v1/atoms/well.proposed_depth", json={"values": {"name": "Depth"}}).status_code == 202


def test_drafts_cant_take_case_values_or_join_case_types(typed, editor, cases):
    _propose(editor, "party.org_name", {"name": "Org name", "data_type": "string"})
    r = cases.post("/api/v1/cases/C1/atoms", json={"values": {"org_name": "Acme"}})
    assert r.status_code == 422 and r.json()["error"]["details"][0]["code"] == "atom_not_published"
    r = cases.post("/api/v1/case-types", json={"name": "Orgs", "atoms": [{"atom": "org_name"}]})
    assert r.status_code == 422 and r.json()["error"]["details"][0]["code"] == "atom_not_published"
