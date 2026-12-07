"""Auth self-check: the dashboard login must actually gate the API.

Before this existed the API had no authentication at all, so anyone who found
the hostname could read the Instagram cookie vault, rewrite DM templates or flip
``dry_run`` to ``false``. This check fails loudly if any of that reopens.

What it covers:
  * anonymous calls to private routes are rejected (401)
  * /api/health stays public for CI and uptime monitors
  * a wrong password is rejected and cannot be retried forever (429 lockout)
  * a correct password yields an HttpOnly session cookie
  * the session works, and logout revokes it server-side
  * cross-site state changes are refused (CSRF guard)
  * the database stores a hash of the token, never the token itself
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("DATABASE_PATH", str(ROOT / "data" / "selfcheck_auth.db"))

USER = "authcheck"
PASSWORD = "authcheck-pw"
os.environ["AUTH_USERNAME"] = USER
os.environ["AUTH_PASSWORD"] = PASSWORD
os.environ["AUTH_PASSWORD_HASH"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from apps.api import auth  # noqa: E402
from apps.api.db import get_conn, init_db  # noqa: E402
from apps.api.main import app  # noqa: E402

PRIVATE = ["/api/settings", "/api/leads", "/api/templates", "/api/system/cookies", "/artifacts/x.png"]


def hash_roundtrip() -> None:
    h = auth.hash_password("hunter2")
    assert h.startswith("pbkdf2_sha256$"), h[:30]
    assert auth.verify_password("hunter2", h) is True
    assert auth.verify_password("hunter3", h) is False
    assert auth.verify_password("hunter2", "garbage") is False
    assert auth.verify_password("hunter2", "") is False
    print("[OK] password hashing verifies and rejects correctly")


def main() -> None:
    init_db()
    # The check reuses data/selfcheck_auth.db between runs, so leftover sessions
    # from an earlier run would break the final "nothing survived logout" assert.
    auth.revoke_all()
    hash_roundtrip()

    with TestClient(app) as client:
        # 1. nothing private is reachable anonymously
        for path in PRIVATE:
            r = client.get(path)
            assert r.status_code == 401, (path, r.status_code)
        print(f"[OK] {len(PRIVATE)} private routes reject anonymous callers")

        # 2. the health probe stays public (CI + uptime monitor depend on it)
        assert client.get("/api/health").status_code == 200
        print("[OK] /api/health stays public")

        # 3. /api/auth/me is honest rather than an error
        me = client.get("/api/auth/me").json()
        assert me["authenticated"] is False and me["user"] is None, me
        print("[OK] /api/auth/me reports anonymous")

        # 4. wrong password is refused, and repeated guesses lock out
        bad = client.post("/api/auth/login", json={"username": USER, "password": "nope"})
        assert bad.status_code == 401, bad.status_code
        for _ in range(auth.MAX_FAILURES + 1):
            client.post("/api/auth/login", json={"username": USER, "password": "nope"})
        locked = client.post("/api/auth/login", json={"username": USER, "password": PASSWORD})
        assert locked.status_code == 429, (locked.status_code, locked.text[:200])
        assert "Retry-After" in locked.headers, dict(locked.headers)
        print(f"[OK] brute force locked out after {auth.MAX_FAILURES} failures (429)")

        # 5. a fresh IP can still sign in
        auth.clear_failures("testclient")
        good = client.post("/api/auth/login",
                           json={"username": USER, "password": PASSWORD})
        assert good.status_code == 200, good.text[:300]
        token = client.cookies.get(auth.COOKIE_NAME)
        assert token, "no session cookie was set"
        assert good.json()["user"] == USER
        print("[OK] correct password yields a session cookie")

        # 6. the cookie is HttpOnly + SameSite=Strict
        raw = good.headers.get("set-cookie", "").lower()
        assert "httponly" in raw, raw
        assert "samesite=strict" in raw, raw
        print("[OK] cookie is HttpOnly and SameSite=Strict")

        # 7. the session is stored as a hash, so a DB copy is not a login
        row = get_conn().execute(
            "SELECT token_hash FROM sessions ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        assert row is not None, "no session row was written"
        assert row["token_hash"] != token, "the raw token was stored in the database"
        assert len(row["token_hash"]) == 64, row["token_hash"]
        print("[OK] only the token hash is persisted")

        # 8. the session opens the private routes
        for path in PRIVATE[:4]:
            r = client.get(path)
            assert r.status_code == 200, (path, r.status_code, r.text[:120])
        print("[OK] authenticated session reaches private routes")

        # 9. cross-site state changes are refused even with a valid cookie
        r = client.post("/api/settings", json={"values": {"dry_run": True}},
                        headers={"origin": "https://evil.example"})
        assert r.status_code == 403, (r.status_code, r.text[:200])
        print("[OK] cross-site POST rejected (403)")

        # 10. logout revokes server-side, not just in the browser
        assert client.post("/api/auth/logout").status_code == 200
        assert client.get("/api/settings").status_code == 401
        left = get_conn().execute("SELECT COUNT(*) AS n FROM sessions").fetchone()["n"]
        assert left == 0, f"{left} session rows survived logout"
        print("[OK] logout revokes the session server-side")

    print("\nall auth checks passed")


if __name__ == "__main__":
    main()
