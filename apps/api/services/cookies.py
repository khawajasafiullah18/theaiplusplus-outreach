"""Cookie vault — import an Instagram session from the dashboard.

Accepts every format people actually have on hand:

  * EditThisCookie / Cookie-Editor JSON export  (``expirationDate``, ``hostOnly``, ``sameSite: "no_restriction"``)
  * Playwright / Puppeteer JSON                  (``expires``, ``sameSite: "None"``)
  * Netscape ``cookies.txt``                      (tab separated, ``#HttpOnly_`` prefix)
  * A raw ``Cookie:`` request header              (``name=value; name2=value2``)

Stored at ``data/cookies.json`` (gitignored, chmod 600 where the OS supports it).
Values are never returned to the frontend in full — only a redacted preview.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

from ..config import settings

COOKIE_PATH = settings.data_dir / "cookies.json"

# sessionid alone is the credential that authenticates the account.
REQUIRED = ("sessionid",)
RECOMMENDED = ("csrftoken", "ds_user_id", "mid", "datr", "ig_did", "rur")

ALLOWED_DOMAINS = (".instagram.com", "instagram.com", "www.instagram.com",
                   ".www.instagram.com", ".cdninstagram.com")

_SAMESITE = {
    "no_restriction": "None", "none": "None", "none_": "None",
    "lax": "Lax", "strict": "Strict",
    "unspecified": "Lax", "": "Lax",
}


class CookieError(ValueError):
    """Raised when the pasted blob cannot be understood or fails validation."""


# --------------------------------------------------------------------------
# parsing
# --------------------------------------------------------------------------
def _as_json(raw: str) -> Any | None:
    try:
        return json.loads(raw)
    except Exception:  # noqa: BLE001
        return None


def _parse_netscape(raw: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or (line.startswith("#") and not line.startswith("#HttpOnly_")):
            continue
        http_only = False
        if line.startswith("#HttpOnly_"):
            http_only = True
            line = line[len("#HttpOnly_"):]
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        domain, _flag, path, secure, expires, name, value = parts[:7]
        out.append({
            "domain": domain,
            "path": path or "/",
            "secure": secure.upper() == "TRUE",
            "httpOnly": http_only,
            "expirationDate": float(expires) if expires not in ("", "0") else None,
            "name": name,
            "value": value,
        })
    return out


def _parse_header(raw: str) -> list[dict[str, Any]]:
    text = re.sub(r"^\s*cookie\s*:\s*", "", raw.strip(), flags=re.I)
    out: list[dict[str, Any]] = []
    for pair in text.split(";"):
        pair = pair.strip()
        if not pair or "=" not in pair:
            continue
        name, _, value = pair.partition("=")
        name = name.strip()
        if name:
            out.append({"name": name, "value": value.strip()})
    return out


def parse_cookies(raw: str) -> list[dict[str, Any]]:
    """Turn any supported blob into a list of loose cookie dicts."""
    if not raw or not raw.strip():
        raise CookieError("Nothing pasted.")

    text = raw.strip()

    # JSON: either a bare array or an object with a cookies/items key.
    data = _as_json(text)
    if data is not None:
        if isinstance(data, dict):
            for key in ("cookies", "items", "data"):
                if isinstance(data.get(key), list):
                    data = data[key]
                    break
            else:
                # single cookie object pasted alone
                data = [data] if "name" in data else []
        if isinstance(data, list):
            items = [d for d in data if isinstance(d, dict) and d.get("name")]
            if not items:
                raise CookieError("JSON found but it contains no named cookies.")
            return items
        raise CookieError("JSON found but it is not a cookie array.")

    # Netscape cookies.txt
    if "\t" in text and any(
        ln.lstrip("#HttpOnly_").split("\t")[0].lstrip(".")
        in {"instagram.com", "www.instagram.com"}
        for ln in text.splitlines() if ln.strip()
    ):
        items = _parse_netscape(text)
        if items:
            return items

    # Raw header
    if "=" in text and ";" in text:
        items = _parse_header(text)
        if items:
            return items

    raise CookieError(
        "Unrecognised format. Paste a Cookie-Editor JSON export, a cookies.txt, "
        "or a raw Cookie: header."
    )


# --------------------------------------------------------------------------
# normalisation -> Playwright add_cookies payload
# --------------------------------------------------------------------------
def _normalise(item: dict[str, Any]) -> dict[str, Any]:
    name = str(item.get("name") or "").strip()
    value = str(item.get("value") or "")
    if not name:
        raise CookieError("A cookie is missing its name.")
    if not value:
        raise CookieError(f"Cookie '{name}' has an empty value.")

    domain = str(item.get("domain") or ".instagram.com").strip() or ".instagram.com"
    path = str(item.get("path") or "/").strip() or "/"

    expires = item.get("expirationDate", item.get("expires"))
    if item.get("session") is True or expires in (None, "", 0, -1):
        expires = -1
    else:
        try:
            expires = float(expires)
        except (TypeError, ValueError):
            expires = -1

    same_site_raw = item.get("sameSite")
    same_site = _SAMESITE.get(
        str(same_site_raw).lower() if same_site_raw is not None else "", "Lax")
    if same_site == "None":
        # browsers reject SameSite=None without Secure, and so does Playwright
        if "secure" not in item:
            item = {**item, "secure": True}

    return {
        "name": name,
        "value": value,
        "domain": domain,
        "path": path,
        "expires": expires,
        "httpOnly": bool(item.get("httpOnly", False)),
        "secure": bool(item.get("secure", True)),
        "sameSite": same_site,
    }


def normalise_all(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: dict[tuple[str, str, str], dict[str, Any]] = {}
    for item in items:
        c = _normalise(item)
        key = (c["name"], c["domain"], c["path"])
        out[key] = c  # last one wins, like a browser would
    return list(out.values())


# --------------------------------------------------------------------------
# validation
# --------------------------------------------------------------------------
def validate(cookies: list[dict[str, Any]]) -> dict[str, Any]:
    if not cookies:
        raise CookieError("No cookies to validate.")

    names = {c["name"] for c in cookies}
    foreign = [c["name"] for c in cookies
               if not any(c["domain"].lstrip(".") == d.lstrip(".")
                          for d in ALLOWED_DOMAINS)]
    if foreign:
        raise CookieError(
            f"{len(foreign)} cookie(s) are not for instagram.com "
            f"({', '.join(sorted(foreign)[:4])}…). Refusing to import.")

    missing = [n for n in REQUIRED if n not in names]
    if missing:
        raise CookieError(
            f"Missing required cookie(s): {', '.join(missing)}. "
            "Without sessionid the import cannot authenticate anything — "
            "export again from a logged-in session.")

    now = time.time()
    expired = [c["name"] for c in cookies
               if c["expires"] not in (-1, 0) and c["expires"] < now]
    if "sessionid" in expired:
        raise CookieError(
            "sessionid has already expired. Log into Instagram and export fresh cookies.")

    missing_recommended = [n for n in RECOMMENDED if n not in names]

    return {
        "count": len(cookies),
        "names": sorted(names),
        "missing_recommended": missing_recommended,
        "expired": sorted(expired),
        "expires_at": _expiry_summary(cookies),
        "warnings": _warnings(cookies, missing_recommended, expired),
    }


def _expiry_summary(cookies: list[dict[str, Any]]) -> str | None:
    for c in cookies:
        if c["name"] == "sessionid" and c["expires"] not in (-1, 0):
            return time.strftime("%Y-%m-%d %H:%M", time.localtime(c["expires"]))
    return None


def _warnings(cookies: list[dict[str, Any]], missing: list[str],
              expired: list[str]) -> list[str]:
    out: list[str] = []
    if missing:
        out.append(
            f"Missing {', '.join(missing)} — Instagram may ask for verification "
            "or reject automated navigation.")
    if expired:
        out.append(f"Expired and will be ignored: {', '.join(expired)}.")
    if len(cookies) < 5:
        out.append("Very few cookies — the export is probably incomplete.")
    return out


# --------------------------------------------------------------------------
# redaction / persistence
# --------------------------------------------------------------------------
def _redact(value: str) -> str:
    if len(value) <= 6:
        return "•••"
    return f"{value[:3]}…{value[-2:]} ({len(value)} chars)"


def summarise(cookies: list[dict[str, Any]]) -> list[dict[str, Any]]:
    now = time.time()
    out = []
    for c in sorted(cookies, key=lambda x: x["name"]):
        expired = c["expires"] not in (-1, 0) and c["expires"] < now
        out.append({
            "name": c["name"],
            "domain": c["domain"],
            "path": c["path"],
            "preview": _redact(c["value"]),
            "httpOnly": c["httpOnly"],
            "secure": c["secure"],
            "sameSite": c["sameSite"],
            "expired": expired,
            "expires": None if c["expires"] in (-1, 0) else time.strftime(
                "%Y-%m-%d", time.localtime(c["expires"])),
        })
    return out


def save(cookies: list[dict[str, Any]], source: str = "manual") -> dict[str, Any]:
    info = validate(cookies)
    payload = {
        "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "source": source,
        "cookies": cookies,
    }
    COOKIE_PATH.parent.mkdir(parents=True, exist_ok=True)
    COOKIE_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    try:
        os.chmod(COOKIE_PATH, 0o600)
    except Exception:  # noqa: BLE001  (Windows: best effort)
        pass
    try:
        from ..db import log_event
        log_event("cookies", f"imported {len(cookies)} cookies ({source})")
    except Exception:  # noqa: BLE001
        pass
    return info


def load_raw() -> dict[str, Any] | None:
    if not COOKIE_PATH.exists():
        return None
    try:
        data = json.loads(COOKIE_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(data, dict) or not isinstance(data.get("cookies"), list):
        return None
    return data


def load() -> list[dict[str, Any]]:
    data = load_raw()
    if not data:
        return []
    try:
        return normalise_all([c for c in data["cookies"] if isinstance(c, dict)])
    except CookieError:
        return []


def status() -> dict[str, Any]:
    data = load_raw()
    if not data:
        return {"present": False, "count": 0, "cookies": []}
    try:
        cookies = normalise_all([c for c in data["cookies"] if isinstance(c, dict)])
    except CookieError:
        return {"present": True, "count": 0, "cookies": [],
                "error": "stored file is unreadable"}
    names = {c["name"] for c in cookies}
    return {
        "present": True,
        "count": len(cookies),
        "saved_at": data.get("saved_at"),
        "source": data.get("source"),
        "names": sorted(names),
        "has_session": "sessionid" in names,
        "missing_recommended": [n for n in RECOMMENDED if n not in names],
        "cookies": summarise(cookies),
    }


def clear() -> bool:
    if COOKIE_PATH.exists():
        COOKIE_PATH.unlink()
        try:
            from ..db import log_event
            log_event("cookies", "cookie vault cleared")
        except Exception:  # noqa: BLE001
            pass
        return True
    return False


# --------------------------------------------------------------------------
# browser application
# --------------------------------------------------------------------------
async def apply_to_context(ctx: Any) -> dict[str, Any]:
    """Push stored cookies into a live Playwright BrowserContext."""
    cookies = load()
    if not cookies:
        return {"applied": 0, "skipped": "no stored cookies"}
    try:
        await ctx.add_cookies(cookies)  # type: ignore[arg-type]
    except Exception as exc:  # noqa: BLE001
        raise CookieError(f"Browser rejected the cookies: {exc}") from exc
    return {"applied": len(cookies), "names": sorted({c["name"] for c in cookies})}
