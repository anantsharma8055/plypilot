"""Sign-in, sessions and who may do what."""
import pytest
from fastapi.testclient import TestClient

from app import auth, matcher, pipeline, settings
from app.main import app

H = {"X-PlyPilot": "1"}


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    for k in ("SIE_API_KEY", "SIE_BASE_URL", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "PLYPILOT_PARSER", "PLYPILOT_SECRET"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(auth, "USERS_FILE", tmp_path / "users.json")
    monkeypatch.setattr(auth, "SECRET_FILE", tmp_path / "secret")
    monkeypatch.setattr(auth, "_fails", {})
    monkeypatch.setattr(matcher, "ALIAS_FILE", tmp_path / "aliases.json")
    monkeypatch.setattr(pipeline, "ORDERS_DIR", tmp_path / "orders")
    monkeypatch.setattr(settings, "SETTINGS_FILE", tmp_path / "settings.json")
    auth.reset_cache()
    yield
    auth.reset_cache()


def client() -> TestClient:
    return TestClient(app, headers=H)


def owner() -> TestClient:
    c = client()
    assert c.post("/api/auth/setup", json={"name": "Anil Sharma", "username": "anil", "password": "timber-market-14"}).status_code == 200
    return c


def test_everything_needs_sign_in_until_setup():
    c = client()
    assert c.get("/api/auth/state").json()["setup_needed"] is True
    for path in ("/api/meta", "/api/orders", "/api/catalogue", "/api/settings", "/api/team"):
        assert c.get(path).status_code == 401
    assert c.get("/").status_code == 200  # the page itself loads and shows the sign-in screen


def test_setup_only_once_and_no_weak_passwords():
    c = client()
    assert c.post("/api/auth/setup", json={"name": "A", "username": "anil", "password": "short"}).status_code == 400
    owner()
    r = client().post("/api/auth/setup", json={"name": "Intruder", "username": "x", "password": "longenough1"})
    assert r.status_code == 400
    assert [u["username"] for u in auth.users()] == ["anil"]


def test_passwords_are_hashed():
    owner()
    raw = auth.USERS_FILE.read_text()
    assert "timber-market-14" not in raw and "scrypt$" in raw


def test_login_logout_and_wrong_password():
    owner()
    c = client()
    assert c.post("/api/auth/login", json={"username": "anil", "password": "wrong-password"}).status_code == 401
    assert c.post("/api/auth/login", json={"username": "nobody", "password": "wrong-password"}).status_code == 401
    assert c.post("/api/auth/login", json={"username": "ANIL", "password": "timber-market-14"}).status_code == 200
    assert c.get("/api/auth/state").json()["user"]["name"] == "Anil Sharma"
    c.post("/api/auth/logout")
    assert c.get("/api/orders").status_code == 401


def test_repeated_failures_are_throttled():
    owner()
    c = client()
    for _ in range(5):
        c.post("/api/auth/login", json={"username": "anil", "password": "nope-nope"})
    assert c.post("/api/auth/login", json={"username": "anil", "password": "timber-market-14"}).status_code == 429


def test_forged_or_tampered_cookie_is_rejected():
    c = owner()
    token = c.cookies.get(auth.COOKIE)
    body, sig = token.rsplit(".", 1)
    c2 = client()
    c2.cookies.set(auth.COOKIE, body + "." + "0" * len(sig))
    assert c2.get("/api/orders").status_code == 401


def test_changes_need_the_header():
    c = owner()
    assert TestClient(app, cookies=dict(c.cookies)).put("/api/settings", json={}).status_code == 403


def test_staff_permissions_and_approval_identity():
    boss = owner()
    assert boss.post("/api/team", json={"name": "Vikas", "username": "vikas", "password": "counter-pass-1"}).status_code == 200
    staff = client()
    assert staff.post("/api/auth/login", json={"username": "vikas", "password": "counter-pass-1"}).status_code == 200
    assert staff.get("/api/orders").status_code == 200
    assert staff.put("/api/settings", json={"tax": {"gst_ply_pct": 5}}).status_code == 403
    assert staff.post("/api/team", json={"name": "X", "username": "xx1", "password": "whatever-123"}).status_code == 403
    assert staff.put("/api/catalogue/PLY-KAL-BWP-18-8X4", json={"rate_per_sqft": 1}).status_code == 403

    approvable = None
    for i in range(5):
        r = staff.post(f"/api/demo/{i}").json()
        if r.get("decision") == "ready_for_approval":
            approvable = r["id"]
            break
    assert approvable, "a demo case should be ready to approve"
    assert staff.post(f"/api/orders/{approvable}/approve", json={}).status_code == 403

    boss.put("/api/team/vikas", json={"can_approve": True})
    r = staff.post(f"/api/orders/{approvable}/approve", json={"approver": "Anil Sharma"})  # can't claim someone else
    assert r.status_code == 200 and r.json()["approved_by"] == "Vikas"


def test_password_reset_and_turning_off_end_sessions():
    boss = owner()
    boss.post("/api/team", json={"name": "Vikas", "username": "vikas", "password": "counter-pass-1"})
    staff = client()
    staff.post("/api/auth/login", json={"username": "vikas", "password": "counter-pass-1"})
    boss.put("/api/team/vikas", json={"password": "brand-new-pass"})
    assert staff.get("/api/orders").status_code == 401
    staff.post("/api/auth/login", json={"username": "vikas", "password": "brand-new-pass"})
    assert staff.get("/api/orders").status_code == 200
    boss.put("/api/team/vikas", json={"active": False})
    assert staff.get("/api/orders").status_code == 401
    assert staff.post("/api/auth/login", json={"username": "vikas", "password": "brand-new-pass"}).status_code == 401


def test_shop_always_keeps_an_owner():
    boss = owner()
    assert boss.put("/api/team/anil", json={"role": "staff"}).status_code == 400
    assert boss.put("/api/team/anil", json={"active": False}).status_code == 400
    assert boss.delete("/api/team/anil").status_code == 400


def test_own_profile_and_password_change():
    c = owner()
    assert c.put("/api/auth/me", json={"name": "Anil S."}).json()["user"]["name"] == "Anil S."
    r = c.put("/api/auth/me", json={"current_password": "wrong-one", "new_password": "another-pass-9"})
    assert r.status_code == 400
    r = c.put("/api/auth/me", json={"current_password": "timber-market-14", "new_password": "another-pass-9"})
    assert r.status_code == 200
    assert c.get("/api/orders").status_code == 200  # this session carries on with a fresh cookie
    assert client().post("/api/auth/login", json={"username": "anil", "password": "another-pass-9"}).status_code == 200


def test_unreachable_database_is_503_never_signed_out_or_setup(monkeypatch):
    """A configured database that doesn't answer must not fall back to empty local files: that showed the
    setup screen and signed people out on Vercel instances that started while the database was busy."""
    from app import db

    def down(*a, **k):
        raise db.DatabaseUnavailable("The shop database didn't answer. Try again in a moment.")

    monkeypatch.setattr(db, "enabled", lambda: True)
    monkeypatch.setattr(db, "query", down)
    monkeypatch.setattr(db, "kv_get", down)
    auth.reset_cache()
    c = client()
    assert c.get("/api/auth/state").status_code == 503
    c.cookies.set(auth.COOKIE, "abc.def")
    assert c.get("/api/orders").status_code == 503
    assert c.post("/api/auth/setup", json={"name": "X", "username": "xxx", "password": "longenough1"}).status_code == 503
    assert not auth.USERS_FILE.exists()


def test_vercel_without_database_refuses_instead_of_using_tmp(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    r = client().get("/api/auth/state")
    assert r.status_code == 503 and "DATABASE_URL" in r.json()["detail"]
