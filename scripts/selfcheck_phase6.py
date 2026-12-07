"""Cookie vault self-check — every supported paste format, validation, redaction.

No network: exercises the parser and validator only.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Self-checks must never touch the live database or the real cookie vault.
import os  # noqa: E402
os.environ.setdefault("DATABASE_PATH", str(ROOT / "data" / "selfcheck.db"))


from apps.api.services import cookies as ck  # noqa: E402

EDIT_THIS_COOKIE = json.dumps([
    {"domain": ".instagram.com", "expirationDate": 1821096001.45, "hostOnly": False,
     "httpOnly": True, "name": "datr", "path": "/", "sameSite": "no_restriction",
     "secure": True, "session": False, "storeId": None, "value": "QGB8ahTaor5FAM_qJMkhIWTB"},
    {"domain": ".instagram.com", "expirationDate": 1828107802.76, "hostOnly": False,
     "httpOnly": True, "name": "sessionid", "path": "/", "sameSite": "no_restriction",
     "secure": True, "session": False, "storeId": None,
     "value": "32288487877%3AMBt7Q5aqAsX2Hi%3A13%3AAYm70tXvMCLFZNGRVAOjajJIF0kxlOEEQYSyMzrPsw"},
    {"domain": ".instagram.com", "expirationDate": 1831131802.76, "hostOnly": False,
     "httpOnly": False, "name": "csrftoken", "path": "/", "sameSite": None,
     "secure": True, "session": False, "storeId": None, "value": "QEehRwnhzj1aNdt31zgZdstsXjx0JwoV"},
], indent=2)

PLAYWRIGHT = json.dumps([
    {"name": "sessionid", "value": "abc123def456ghi", "domain": ".instagram.com",
     "path": "/", "expires": 1893456000, "httpOnly": True, "secure": True, "sameSite": "None"},
    {"name": "csrftoken", "value": "xyz789", "domain": ".instagram.com", "path": "/",
     "expires": -1, "httpOnly": False, "secure": True, "sameSite": "Lax"},
])

NETSCAPE = "\n".join([
    "# Netscape HTTP Cookie File",
    ".instagram.com\tTRUE\t/\tTRUE\t1828107802\tsessionid\tNETSCAPE_SESSION_VALUE_123",
    "#HttpOnly_.instagram.com\tTRUE\t/\tTRUE\t1831131802\tcsrftoken\tNETSCAPE_CSRF",
    ".instagram.com\tTRUE\t/\tTRUE\t1821096001\tdatr\tNETSCAPE_DATR",
])

HEADER = "Cookie: sessionid=HEADER_SESSION_VALUE; csrftoken=HEADER_CSRF; mid=HEADER_MID"

EXPIRED = json.dumps([
    {"name": "sessionid", "value": "old", "domain": ".instagram.com",
     "expirationDate": 1000000, "secure": True},
])

MISSING = json.dumps([
    {"name": "csrftoken", "value": "only-csrf", "domain": ".instagram.com"},
])

FOREIGN = json.dumps([
    {"name": "sessionid", "value": "leak", "domain": ".example.com"},
])

WRAPPED = json.dumps({"cookies": [{"name": "sessionid", "value": "wrapped", "domain": ".instagram.com"}]})


def run(label: str, raw: str, expect_ok: bool = True) -> None:
    try:
        items = ck.parse_cookies(raw)
        cookies = ck.normalise_all(items)
        info = ck.validate(cookies)
        status = "OK  " if expect_ok else "UNEXPECTED PASS"
        print(f"[{status}] {label}: {info['count']} cookies -> {', '.join(info['names'])}")
        if info["warnings"]:
            for w in info["warnings"]:
                print(f"          warn: {w}")
        for c in cookies:
            assert c["sameSite"] in {"None", "Lax", "Strict"}, c
            assert isinstance(c["expires"], float | int), c
            assert c["domain"], c
    except ck.CookieError as exc:
        status = "OK  " if not expect_ok else "FAIL"
        print(f"[{status}] {label}: rejected — {exc}")
        if expect_ok:
            raise


def main() -> None:
    print("— formats —")
    run("EditThisCookie JSON", EDIT_THIS_COOKIE)
    run("Playwright JSON", PLAYWRIGHT)
    run("Netscape cookies.txt", NETSCAPE)
    run("Raw Cookie header", HEADER)
    run("Object wrapper {cookies:[…]}", WRAPPED)

    print("\n— should be rejected —")
    run("expired sessionid", EXPIRED, expect_ok=False)
    run("missing sessionid", MISSING, expect_ok=False)
    run("foreign domain", FOREIGN, expect_ok=False)
    run("garbage text", "hello world this is not a cookie", expect_ok=False)
    run("empty", "   ", expect_ok=False)

    print("\n— redaction —")
    cookies = ck.normalise_all(ck.parse_cookies(EDIT_THIS_COOKIE))
    rows = ck.summarise(cookies)
    for r in rows:
        print(f"  {r['name']:<12} {r['preview']:<24} sameSite={r['sameSite']:<5} "
              f"expires={r['expires']} expired={r['expired']}")
        assert "AMBt7Q5aqAsX2Hi" not in r["preview"], "value leaked into preview!"
    leaked = [r for r in rows if len(r["preview"]) > 30]
    assert not leaked, f"preview too long, possible leak: {leaked}"

    print("\n— normalisation —")
    pw = ck.normalise_all(ck.parse_cookies(PLAYWRIGHT))
    session = next(c for c in pw if c["name"] == "sessionid")
    assert session["sameSite"] == "None" and session["expires"] == 1893456000.0
    csrf = next(c for c in pw if c["name"] == "csrftoken")
    assert csrf["expires"] == -1, "session cookie should be -1"
    print(f"  sameSite None kept, session cookie expires=-1  ✓")

    ns = ck.normalise_all(ck.parse_cookies(NETSCAPE))
    httponly = next(c for c in ns if c["name"] == "csrftoken")
    assert httponly["httpOnly"] is True, "#HttpOnly_ prefix not honoured"
    print(f"  #HttpOnly_ prefix honoured  ✓")

    dup = json.dumps([
        {"name": "a", "value": "1", "domain": ".instagram.com"},
        {"name": "a", "value": "2", "domain": ".instagram.com"},
    ])
    deduped = ck.normalise_all(ck.parse_cookies(dup))
    assert len(deduped) == 1 and deduped[0]["value"] == "2"
    print(f"  duplicates collapse, last wins  ✓")

    print("\nPHASE 6 OK")


if __name__ == "__main__":
    main()
