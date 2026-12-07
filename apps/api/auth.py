"""Session-cookie authentication for the operator dashboard.

Why this exists
---------------
The API started life as a localhost tool, so it has no notion of users: every
route trusts its caller. That is fine on ``127.0.0.1`` and unacceptable once the
dashboard is published, because the same routes can read the Instagram cookie
vault, rewrite DM templates and flip ``dry_run`` to ``false``.

There is exactly one account. Credentials come from the environment:

    AUTH_USERNAME       default "usama"
    AUTH_PASSWORD_HASH  pbkdf2_sha256$<iterations>$<salt-hex>$<hash-hex>
    AUTH_PASSWORD       plaintext alternative, hashed once at startup
    AUTH_SESSION_HOURS  how long a login lasts (default 168 = 7 days)

Prefer the hash: ``python -m apps.api.auth hash 'the-password'`` prints one.

Sessions
--------
A login mints a random token, sends it in an HttpOnly cookie and stores only its
SHA-256 in the ``sessions`` table. That gives real logout and revocation without
adding a framework: deleting the row ends the session immediately.

Cookie flags are ``HttpOnly``, ``SameSite=Strict`` and ``Secure`` when the request
arrived over HTTPS (nginx sets ``X-Forwarded-Proto``). SameSite=Strict is what
makes cross-site CSRF impossible for state-changing requests; the header check in
``csrf_ok`` is belt-and-braces for clients that ignore the attribute.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from .db import now_iso, transaction, get_conn

log = logging.getLogger("outreach.auth")

COOKIE_NAME = "outreach_session"
PBKDF2_ITERATIONS = 240_000
MAX_FAILURES = 5
LOCKOUT_SECONDS = 15 * 60


# --- password hashing --------------------------------------------------------
def hash_password(password: str, *, iterations: int = PBKDF2_ITERATIONS,
                  salt: str | None = None) -> str:
    """Return ``pbkdf2_sha256$iterations$salt$hash`` (all hex except prefix)."""
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), iterations
    )
    return f"pbkdf2_sha256${iterations}${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """Constant-time check against a stored hash. False on any malformed input."""
    try:
        algo, iterations, salt, expected = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iterations)
        )
        return hmac.compare_digest(digest.hex(), expected)
    except (ValueError, TypeError):
        return False


# --- configured account ------------------------------------------------------
def username() -> str:
    return os.getenv("AUTH_USERNAME", "usama").strip() or "usama"


def _configured_hash() -> str:
    """Resolve the password hash, hashing AUTH_PASSWORD lazily if needed."""
    hashed = os.getenv("AUTH_PASSWORD_HASH", "").strip()
    if hashed:
        return hashed
    plain = os.getenv("AUTH_PASSWORD", "")
    if plain:
        # Cheap to compute once and keeps the nightly deploy from needing a
        # pre-hashed secret in .env.
        return hash_password(plain)
    return ""


def auth_configured() -> bool:
    return bool(_configured_hash())


def session_hours() -> int:
    try:
        return max(1, int(os.getenv("AUTH_SESSION_HOURS", "168")))
    except ValueError:
        return 168


def check_credentials(user: str, password: str) -> bool:
    stored = _configured_hash()
    if not stored:
        return False
    # Compare both fields to avoid leaking which one was wrong through timing.
    user_ok = hmac.compare_digest(user.strip(), username())
    pass_ok = verify_password(password, stored)
    return user_ok and pass_ok


# --- brute-force throttle ----------------------------------------------------
# In-process on purpose: the deployment runs a single uvicorn worker, and an
# attacker cannot spread a password guess across workers they do not control.
_failures: dict[str, list[float]] = {}


def _now() -> float:
    return datetime.now(timezone.utc).timestamp()


def locked_out(ip: str) -> int:
    """Seconds remaining on an active lockout, or 0 when the caller may try."""
    stamps = [t for t in _failures.get(ip, []) if _now() - t < LOCKOUT_SECONDS]
    _failures[ip] = stamps
    if len(stamps) >= MAX_FAILURES:
        return int(LOCKOUT_SECONDS - (_now() - stamps[0])) + 1
    return 0


def note_failure(ip: str) -> None:
    _failures.setdefault(ip, []).append(_now())


def clear_failures(ip: str) -> None:
    _failures.pop(ip, None)


def attempts_left(ip: str) -> int:
    """How many tries remain before a lockout, for the error message."""
    stamps = [t for t in _failures.get(ip, []) if _now() - t < LOCKOUT_SECONDS]
    return max(0, MAX_FAILURES - len(stamps))


# --- sessions ----------------------------------------------------------------
def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(*, ip: str = "", user_agent: str = "") -> tuple[str, str]:
    """Mint a session. Returns ``(token, expires_at_iso)``."""
    token = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(hours=session_hours())
    with transaction() as conn:
        conn.execute(
            "INSERT INTO sessions(token_hash, username, created_at, expires_at,"
            " last_seen_at, ip, user_agent) VALUES (?,?,?,?,?,?,?)",
            (_token_hash(token), username(), now_iso(),
             expires.isoformat(timespec="seconds"), now_iso(), ip, user_agent[:400]),
        )
    return token, expires.isoformat(timespec="seconds")


def session_for(token: str) -> dict | None:
    """Return the session row for ``token`` when it is valid and unexpired."""
    if not token:
        return None
    row = get_conn().execute(
        "SELECT * FROM sessions WHERE token_hash = ?", (_token_hash(token),)
    ).fetchone()
    if row is None:
        return None
    if row["expires_at"] <= now_iso():
        revoke(token)
        return None
    return {k: row[k] for k in row.keys()}


def touch(token: str) -> None:
    """Record activity so an active operator is not silently expired."""
    with transaction() as conn:
        conn.execute(
            "UPDATE sessions SET last_seen_at = ? WHERE token_hash = ?",
            (now_iso(), _token_hash(token)),
        )


def revoke(token: str) -> None:
    with transaction() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


def revoke_all() -> int:
    with transaction() as conn:
        cur = conn.execute("DELETE FROM sessions")
        return cur.rowcount


def purge_expired() -> None:
    with transaction() as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now_iso(),))


# --- request helpers ---------------------------------------------------------
def is_https(scope) -> bool:
    """True when the original client request used HTTPS (proxy-aware)."""
    if scope.get("scheme") == "https":
        return True
    for key, value in scope.get("headers") or []:
        if key == b"x-forwarded-proto":
            return value.decode("latin-1").split(",")[0].strip() == "https"
    return False


def client_ip(scope) -> str:
    for key, value in scope.get("headers") or []:
        if key == b"x-forwarded-for":
            return value.decode("latin-1").split(",")[0].strip()
    client = scope.get("client")
    return client[0] if client else ""


def csrf_ok(scope) -> bool:
    """Reject cross-site state changes for clients that ignore SameSite.

    Browsers always send Sec-Fetch-Site on fetch/XHR; when a request claims to
    come from another origin we refuse it even if the cookie came along.
    """
    headers = {k.decode("latin-1").lower(): v.decode("latin-1")
               for k, v in scope.get("headers") or []}
    if headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        return False
    origin = headers.get("origin")
    if origin:
        host = headers.get("host", "")
        if urlsplit(origin).netloc and urlsplit(origin).netloc != host:
            return False
    return True


# --- path policy -------------------------------------------------------------
#: Reachable without a session. The SPA shell and hashed bundles carry no
#: secrets, and the login screen cannot render without them.
PUBLIC_PREFIXES = (
    "/assets/",
    "/favicon",
    "/api/auth/",       # login / logout / me handle their own checks
    "/api/health",      # CI + uptime monitor; booleans only, no credentials
)

#: Everything else under /api and /artifacts needs a session. /artifacts holds
#: run screenshots of real DMs, so it is treated as private data.
def needs_auth(path: str, method: str) -> bool:
    if method == "OPTIONS":
        return False
    if path.startswith("/api/"):
        return not any(path.startswith(p) for p in PUBLIC_PREFIXES)
    if path.startswith("/artifacts/"):
        return True
    return False


def _cookie_value(scope) -> str:
    """Pull the session token out of the Cookie header."""
    for key, value in scope.get("headers") or []:
        if key == b"cookie":
            for part in value.decode("latin-1").split(";"):
                name, _, raw = part.strip().partition("=")
                if name == COOKIE_NAME:
                    return raw
    return ""


class SessionMiddleware:
    """Reject unauthenticated access to the API and to run artifacts.

    Deliberately a plain ASGI middleware rather than a router dependency: the
    artifacts are mounted as a StaticFiles sub-app, which FastAPI dependencies
    do not cover, and a route-by-route dependency is easy to forget on the next
    endpoint somebody adds.
    """

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        path = scope.get("path", "")
        method = scope.get("method", "GET")

        if not needs_auth(path, method):
            return await self.app(scope, receive, send)

        token = _cookie_value(scope)
        session = session_for(token)

        if session:
            if method not in ("GET", "HEAD"):
                if not csrf_ok(scope):
                    return await self._deny(
                        scope, send, 403, "Cross-site request rejected",
                        clear_cookie=False)
            touch(token)
            scope.setdefault("state", {})["session"] = session
            return await self.app(scope, receive, send)

        return await self._deny(scope, send, 401, "Not authenticated")

    async def _deny(self, scope, send, code: int, detail: str, *,
                    clear_cookie: bool = True) -> None:
        body = ('{"detail":"%s"}' % detail).encode("utf-8")
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
            (b"cache-control", b"no-store"),
        ]
        if clear_cookie:
            # Drop a stale/unknown cookie so the browser stops resending it.
            # NOT done for CSRF rejections: the caller's own session is still
            # valid, and clearing it would log the operator out as a side effect
            # of someone else's cross-site request.
            headers.append(
                (b"set-cookie", f"{COOKIE_NAME}=; Path=/; Max-Age=0; "
                                f"HttpOnly; SameSite=Strict".encode()))
        await send({
            "type": "http.response.start",
            "status": code,
            "headers": headers,
        })
        await send({"type": "http.response.body", "body": body})


def cli(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "hash":
        print(hash_password(argv[1]))
        print("# put this in .env as AUTH_PASSWORD_HASH=...", file=os.sys.stderr)
        return 0
    print("usage: python -m apps.api.auth hash <password>")
    return 2


if __name__ == "__main__":
    raise SystemExit(cli(os.sys.argv[1:]))
