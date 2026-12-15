from app import login_limit
from tests.conftest import PASSWORD


def test_requests_need_a_token(client):
    assert client.get("/api/v1/atoms").status_code == 401
    r = client.get("/api/v1/atoms", headers={"Authorization": "Bearer atr_nope"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_token"


def test_wrong_password(client):
    r = client.post("/internal/auth/login", json={"username": "admin", "password": "wrong"})
    assert r.status_code == 401


def test_scopes_follow_roles(editor, reviewer):
    assert editor.post("/internal/fields", json={"key": "x", "label": "X", "type": "text"}).status_code == 403
    assert editor.get("/internal/review-queue").status_code == 403
    assert reviewer.get("/internal/review-queue").status_code == 200


def test_api_tokens_are_limited_to_role_scopes_and_revocable(client, editor):
    r = editor.post("/internal/tokens", json={"name": "too much", "scopes": ["schema:admin"]})
    assert r.status_code == 403
    r = editor.post("/internal/tokens", json={"name": "read only", "scopes": ["atoms:read"]})
    assert r.status_code == 201
    token = r.json()["token"]
    h = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/atoms", headers=h).status_code == 200
    assert client.post("/api/v1/atoms", headers=h, json={"values": {"name": "x"}}).status_code == 403
    assert editor.delete(f"/internal/tokens/{r.json()['id']}").status_code == 204
    assert client.get("/api/v1/atoms", headers=h).status_code == 401


def test_logout_revokes_session(editor):
    assert editor.post("/internal/auth/logout").status_code == 204
    assert editor.get("/internal/auth/me").status_code == 401


def test_admin_creates_service_account_with_token(client, admin):
    r = admin.post("/internal/users", json={"username": "svc-editor", "roles": ["atom_editor"], "is_service_account": True})
    assert r.status_code == 201
    t = admin.post("/internal/tokens", json={"name": "svc", "user_id": r.json()["id"]})
    assert t.status_code == 201 and set(t.json()["scopes"]) == {"atoms:read", "atoms:write"}


def _login(client, username, password):
    return client.post("/internal/auth/login", json={"username": username, "password": password})


def test_change_own_password(client, editor):
    other = _login(client, "editor", PASSWORD).json()["token"]
    url = "/internal/auth/password"
    assert editor.post(url, json={"current_password": "nope", "new_password": "a-better-password"}).status_code == 400
    assert editor.post(url, json={"current_password": PASSWORD, "new_password": "short"}).status_code == 422
    assert editor.post(url, json={"current_password": PASSWORD, "new_password": "a-better-password"}).status_code == 204
    # this session stays, the others end
    assert editor.get("/internal/auth/me").status_code == 200
    assert client.get("/internal/auth/me", headers={"Authorization": f"Bearer {other}"}).status_code == 401
    assert _login(client, "editor", PASSWORD).status_code == 401
    assert _login(client, "editor", "a-better-password").status_code == 200


def test_api_tokens_cannot_change_the_password(client, editor):
    raw = editor.post("/internal/tokens", json={"name": "script"}).json()["token"]
    r = client.post("/internal/auth/password", headers={"Authorization": f"Bearer {raw}"},
                    json={"current_password": PASSWORD, "new_password": "a-better-password"})
    assert r.status_code == 403


def test_admin_resets_a_password(client, admin, editor):
    assert admin.patch(f"/internal/users/{editor.user['id']}", json={"password": "short"}).status_code == 422
    assert admin.patch(f"/internal/users/{editor.user['id']}", json={"password": "given-by-admin"}).status_code == 200
    assert editor.get("/internal/auth/me").status_code == 401
    assert _login(client, "editor", "given-by-admin").status_code == 200


def test_repeated_failed_sign_ins_are_refused(client):
    for _ in range(login_limit.MAX_PER_USER):
        assert _login(client, "admin", "wrong").status_code == 401
    r = _login(client, "admin", PASSWORD)
    assert r.status_code == 429 and r.json()["error"]["code"] == "too_many_attempts"
    assert _login(client, "editor", PASSWORD).status_code == 200  # other users aren't affected


def test_a_successful_sign_in_clears_the_count(client):
    for _ in range(3):
        for _ in range(login_limit.MAX_PER_USER - 1):
            assert _login(client, "admin", "wrong").status_code == 401
        assert _login(client, "admin", PASSWORD).status_code == 200


def test_failed_sign_ins_are_limited_per_address(client):
    for i in range(login_limit.MAX_PER_ADDRESS):
        assert _login(client, f"guess-{i}", "wrong").status_code == 401
    assert _login(client, "admin", PASSWORD).status_code == 429
