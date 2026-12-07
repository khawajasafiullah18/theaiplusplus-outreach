"""HTTP + SSE API surface consumed by the dashboard."""
from __future__ import annotations

import csv
import io
import json
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import auth, llm
from .browser import launcher
from .browser import selectors as sel
from .browser.session import BrowserSession, BrowserUnavailable
from .config import OVERRIDABLE, settings
from .db import (execute, get_settings, log_event, now_iso, query, query_one,
                 rows_to_dicts, runtime_config, set_setting)
from .guardrails import check_can_send, check_run_start, next_delay_seconds, sent_today
from .services import events, icp as icp_svc, leads as lead_svc, orchestrator
from .services import replies as replies_svc
from .services import cookies as cookie_svc
from .services import qualify as q_svc
from .services import templates as tpl_svc

router = APIRouter(prefix="/api")


# --- models ------------------------------------------------------------------
class SettingsPatch(BaseModel):
    values: dict[str, Any]


class StartRun(BaseModel):
    city: str = Field(min_length=2, max_length=120)
    targets: int | None = Field(default=None, ge=1, le=50)
    dry_run: bool | None = None
    simulate: bool = False
    # Per-run qualification checklist (see services/checks.py). None = all
    # checks that can actually be verified are enforced.
    checks: list[str] | None = None
    # Per-run human pacing. None falls back to the stored settings.
    min_delay_minutes: float | None = Field(default=None, ge=0, le=240)
    max_delay_minutes: float | None = Field(default=None, ge=0, le=240)


class TemplateIn(BaseModel):
    segment: str
    name: str
    body: str
    weight: int = 1


class StatusIn(BaseModel):
    status: str


class IcpIn(BaseModel):
    data: dict[str, Any]


# --- auth --------------------------------------------------------------------
class LoginBody(BaseModel):
    username: str = Field(default="", max_length=120)
    password: str = Field(default="", max_length=400)


@router.post("/auth/login")
async def login(body: LoginBody, request: Request) -> JSONResponse:
    """Exchange the operator's credentials for a session cookie."""
    ip = auth.client_ip(request.scope)
    remaining = auth.locked_out(ip)
    if remaining:
        raise HTTPException(
            status_code=429,
            detail=f"Too many attempts. Try again in {remaining // 60 + 1} minutes.",
            headers={"Retry-After": str(remaining)},
        )

    if not auth.auth_configured():
        raise HTTPException(
            status_code=503,
            detail="No password configured on the server (set AUTH_PASSWORD_HASH).",
        )

    if not auth.check_credentials(body.username, body.password):
        auth.note_failure(ip)
        left = auth.attempts_left(ip)
        log_event("auth", "login failed", f"{body.username or '(blank)'} from {ip}",
                  level="warn")
        raise HTTPException(
            status_code=401,
            detail="Wrong username or password."
                   + (f" {left} attempt(s) left." if left else ""),
        )

    auth.clear_failures(ip)
    user_agent = request.headers.get("user-agent", "")
    token, expires = auth.create_session(ip=ip, user_agent=user_agent)
    log_event("auth", "login ok", f"{auth.username()} from {ip}")

    response = JSONResponse({
        "ok": True,
        "user": auth.username(),
        "expires_at": expires,
    })
    response.set_cookie(
        auth.COOKIE_NAME,
        token,
        max_age=auth.session_hours() * 3600,
        httponly=True,
        samesite="strict",
        secure=auth.is_https(request.scope),
        path="/",
    )
    return response


@router.post("/auth/logout")
async def logout(request: Request) -> JSONResponse:
    token = request.cookies.get(auth.COOKIE_NAME, "")
    if token:
        auth.revoke(token)
    log_event("auth", "logout", auth.username())
    response = JSONResponse({"ok": True})
    response.delete_cookie(auth.COOKIE_NAME, path="/", samesite="strict")
    return response


@router.get("/auth/me")
async def me(request: Request) -> dict[str, Any]:
    """Always 200: the SPA uses this to decide between login and dashboard."""
    token = request.cookies.get(auth.COOKIE_NAME, "")
    session = auth.session_for(token)
    if not session:
        return {"authenticated": False, "user": None, "expires_at": None,
                "configured": auth.auth_configured()}
    return {
        "authenticated": True,
        "user": session["username"],
        "expires_at": session["expires_at"],
        "configured": True,
    }


# --- system ------------------------------------------------------------------
@router.get("/health")
async def health() -> dict[str, Any]:
    cfg = runtime_config()
    decision = check_can_send(cfg)
    return {
        "ok": True,
        "time": now_iso(),
        "llm": {
            "configured": llm.available(),
            "model": settings.llm_model,
            "base_url": settings.llm_base_url,
        },
        "browser": {"cdp_url": settings.cdp_url, "connected": launcher.connected(settings.cdp_url)},
        "guardrails": {
            "allowed_now": decision.allowed,
            "reason": decision.reason,
            "sent_today": sent_today(),
            "daily_cap": cfg.get("daily_dm_cap"),
            "dry_run": cfg.get("dry_run"),
            "kill_switch": cfg.get("kill_switch"),
            "next_delay_seconds": next_delay_seconds(cfg),
        },
        "run": {"active": orchestrator.is_running(),
                "run_id": orchestrator.current_run_id()},
    }


@router.post("/system/browser/launch")
async def system_browser_launch() -> dict[str, Any]:
    """One click: attach to the debug browser, or start one and wait for it."""
    result = await launcher.launch(settings.cdp_url, settings.data_dir)
    result["cdp_url"] = settings.cdp_url
    if result.get("ok"):
        log_event("system", "Browser connected", f"CDP :{result['port']}", level="ok")
    return result


@router.get("/system/login")
async def system_login() -> dict[str, Any]:
    """Attach to Chrome, push stored cookies, and report the Instagram login state."""
    sel.set_cache_path(settings.data_dir / "selector_cache.json")
    try:
        async with BrowserSession(settings.cdp_url, settings.artifacts_dir, "login-check") as s:
            from .browser.instagram import InstagramClient

            ig = InstagramClient(s)
            state = await ig.login_state()
            state["screenshot"] = await s.shot("login-check")
            state["cookies_applied"] = s.cookie_report.get("applied", 0)
            return {"ok": True, **state}
    except BrowserUnavailable as exc:
        return {"ok": False, "logged_in": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "logged_in": False, "error": f"{type(exc).__name__}: {exc}"}


# --- cookie vault ------------------------------------------------------------
class CookieImport(BaseModel):
    raw: str = Field(min_length=1, max_length=200_000)


@router.get("/system/cookies")
async def get_cookies() -> dict[str, Any]:
    return cookie_svc.status()


@router.post("/system/cookies/validate")
async def validate_cookies(payload: CookieImport) -> dict[str, Any]:
    """Parse + validate a pasted blob without storing it."""
    try:
        items = cookie_svc.parse_cookies(payload.raw)
        cookies = cookie_svc.normalise_all(items)
        info = cookie_svc.validate(cookies)
    except cookie_svc.CookieError as exc:
        raise HTTPException(400, str(exc)) from None
    return {"ok": True, **info, "cookies": cookie_svc.summarise(cookies)}


@router.post("/system/cookies")
async def import_cookies(payload: CookieImport) -> dict[str, Any]:
    """Validate, store, then prove the session works by hitting Instagram."""
    try:
        items = cookie_svc.parse_cookies(payload.raw)
        cookies = cookie_svc.normalise_all(items)
        info = cookie_svc.save(cookies)
    except cookie_svc.CookieError as exc:
        raise HTTPException(400, str(exc)) from None

    verified: dict[str, Any] = {"checked": False}
    try:
        sel.set_cache_path(settings.data_dir / "selector_cache.json")
        async with BrowserSession(settings.cdp_url, settings.artifacts_dir,
                                  "cookie-verify") as s:
            from .browser.instagram import InstagramClient

            state = await InstagramClient(s).login_state()
            verified = {
                "checked": True,
                "logged_in": bool(state.get("logged_in")),
                "handle": state.get("handle"),
                "applied": s.cookie_report.get("applied", 0),
                "screenshot": await s.shot("cookie-verify"),
            }
    except Exception as exc:  # noqa: BLE001
        verified = {"checked": False, "error": f"{type(exc).__name__}: {exc}"}

    return {"ok": True, **info, "verified": verified, "status": cookie_svc.status()}


@router.delete("/system/cookies")
async def delete_cookies() -> dict[str, Any]:
    return {"deleted": cookie_svc.clear()}


@router.post("/system/purge-disqualified")
async def purge_disqualified() -> dict[str, Any]:
    n = query_one("SELECT COUNT(*) n FROM leads WHERE qualification='disqualified'")
    execute("DELETE FROM leads WHERE qualification='disqualified'")
    log_event("system", f"purged {n['n']} disqualified leads")
    return {"deleted": int(n["n"]) if n else 0}


@router.post("/system/reset-selectors")
async def reset_selectors() -> dict[str, Any]:
    sel.set_cache_path(settings.data_dir / "selector_cache.json")
    sel.reset_cache()
    log_event("system", "selector cache reset")
    return {"ok": True}


# --- settings ----------------------------------------------------------------
@router.get("/settings")
async def get_all_settings() -> dict[str, Any]:
    return {"env": runtime_config(), "stored": get_settings(),
            "overridable": sorted(OVERRIDABLE), "config": {
                "llm_model": settings.llm_model,
                "cdp_url": settings.cdp_url,
                "db": str(settings.db_file()),
                "data_dir": str(settings.data_dir),
            }}


@router.put("/settings")
async def patch_settings(patch: SettingsPatch) -> dict[str, Any]:
    applied: dict[str, Any] = {}
    for key, raw in patch.values.items():
        if key not in OVERRIDABLE:
            continue
        caster = OVERRIDABLE[key]
        try:
            if caster is bool:
                value = raw if isinstance(raw, bool) else str(raw).lower() in {"1", "true", "yes", "on"}
            elif caster is int:
                value = int(raw)
            elif caster is float:
                value = float(raw)
            else:
                value = str(raw)
        except (TypeError, ValueError):
            raise HTTPException(400, f"Invalid value for {key}: {raw!r}") from None
        set_setting(key, value)
        applied[key] = value

    cfg = runtime_config()
    if cfg["min_delay_minutes"] > cfg["max_delay_minutes"]:
        raise HTTPException(400, "min_delay_minutes cannot exceed max_delay_minutes")
    log_event("settings", f"updated {', '.join(applied) or 'nothing'}")
    return {"applied": applied, "env": cfg}


# --- ICP ---------------------------------------------------------------------
@router.get("/icp")
async def get_icp() -> dict[str, Any]:
    return icp_svc.load_icp()


@router.put("/icp")
async def put_icp(payload: IcpIn) -> dict[str, Any]:
    icp_svc.save_icp(payload.data)
    log_event("icp", "ICP configuration updated")
    return icp_svc.load_icp()


# --- templates ---------------------------------------------------------------
@router.get("/templates")
async def get_templates(segment: str | None = None) -> dict[str, Any]:
    return {"templates": tpl_svc.list_templates(segment)}


@router.post("/templates")
async def create_template(t: TemplateIn) -> dict[str, Any]:
    tid = tpl_svc.upsert_template(t.segment, t.name, t.body, t.weight)
    if not tid:
        raise HTTPException(400, "Could not save template")
    return {"id": tid}


@router.delete("/templates/{template_id}")
async def remove_template(template_id: int) -> dict[str, Any]:
    tpl_svc.delete_template(template_id)
    return {"ok": True}


@router.post("/templates/seed")
async def seed_templates(force: bool = False) -> dict[str, Any]:
    n = tpl_svc.seed_templates(force=force)
    return {"seeded": n, "total": len(tpl_svc.list_templates())}


@router.post("/templates/preview")
async def preview_template(payload: dict[str, Any]) -> dict[str, Any]:
    body = str(payload.get("body") or "")
    rendered = tpl_svc.render(body, name="Swan", username="swansmedia",
                              city=str(payload.get("city") or "Austin, Texas"))
    issues = q_svc.sanity_check(rendered, icp_svc.load_icp())
    return {"rendered": rendered, "issues": issues}


# --- leads -------------------------------------------------------------------
@router.get("/leads")
async def get_leads(status: str | None = None, segment: str | None = None,
                    search: str | None = None, priority: str | None = None,
                    limit: int = Query(200, le=1000),
                    offset: int = 0) -> dict[str, Any]:
    return {
        "leads": lead_svc.list_leads(status=status, segment=segment, search=search,
                                     priority=priority, limit=limit, offset=offset),
        "stats": lead_svc.stats(),
    }


@router.get("/leads/stats")
async def lead_stats() -> dict[str, Any]:
    return lead_svc.stats()


@router.patch("/leads/{lead_id}")
async def patch_lead(lead_id: int, payload: StatusIn) -> dict[str, Any]:
    if not lead_svc.get_lead(lead_id):
        raise HTTPException(404, "lead not found")
    try:
        lead_svc.set_status(lead_id, payload.status, guarded=True)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    return {"ok": True}


@router.post("/leads/{lead_id}/status")
async def set_lead_funnel(lead_id: int, payload: StatusIn) -> dict[str, Any]:
    """Manual funnel move: interested / booked / not interested."""
    if not lead_svc.get_lead(lead_id):
        raise HTTPException(404, "lead not found")
    try:
        lead = replies_svc.set_manual_status(lead_id, payload.status)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return {"ok": True, "lead": lead}


@router.post("/leads/monitor")
async def monitor_all_replies() -> dict[str, Any]:
    """Check every awaiting-reply lead for a genuine inbound message."""
    return await replies_svc.monitor(run_id=None)


@router.get("/messages")
async def get_messages(limit: int = Query(100, le=500)) -> dict[str, Any]:
    return {"messages": rows_to_dicts(query(
        "SELECT * FROM messages ORDER BY id DESC LIMIT ?", (limit,)))}


# --- runs --------------------------------------------------------------------
@router.post("/runs")
async def start_run(payload: StartRun) -> dict[str, Any]:
    cfg = runtime_config()
    if cfg.get("kill_switch") and not payload.simulate:
        raise HTTPException(409, "Kill switch is engaged.")

    if payload.min_delay_minutes is not None and payload.max_delay_minutes is not None:
        if payload.min_delay_minutes > payload.max_delay_minutes:
            raise HTTPException(400, "The minimum pacing cannot exceed the maximum.")

    targets = int(payload.targets or cfg.get("targets_per_run", 3))

    # Resolve the *effective* mode before validating quotas: a request that
    # omits `dry_run` inherits the stored setting, and a live run must never
    # skip the cap check just because the field was absent.
    effective_dry = bool(cfg.get("dry_run")) if payload.dry_run is None \
        else bool(payload.dry_run)

    # A started run finishes every lead it was given, so the daily quota is
    # checked here — once — instead of killing the run halfway through.
    if not payload.simulate and not effective_dry:
        decision = check_run_start(cfg, targets)
        if not decision.allowed:
            raise HTTPException(409, decision.reason)

    try:
        run_id = await orchestrator.start_run(
            payload.city, payload.targets, payload.dry_run, simulate=payload.simulate,
            checks=payload.checks,
            min_delay=payload.min_delay_minutes,
            max_delay=payload.max_delay_minutes,
        )
    except orchestrator.RunBusy as exc:
        raise HTTPException(409, str(exc)) from None
    return {"run_id": run_id, "status": "queued", "simulate": payload.simulate}


@router.get("/runs")
async def get_runs(limit: int = 50) -> dict[str, Any]:
    return {"runs": orchestrator.list_runs(limit),
            "active": orchestrator.is_running(),
            "active_id": orchestrator.current_run_id()}


@router.get("/runs/{run_id}")
async def get_run(run_id: int) -> dict[str, Any]:
    run = orchestrator.get_run(run_id)
    if not run:
        raise HTTPException(404, "run not found")
    return run


@router.post("/runs/{run_id}/abort")
async def abort(run_id: int) -> dict[str, Any]:
    ok = await orchestrator.abort_run(run_id)
    return {"aborted": ok}


@router.post("/runs/{run_id}/monitor")
async def monitor_run_replies(run_id: int) -> dict[str, Any]:
    """Check only the leads this run contacted, and flag real replies."""
    if not orchestrator.get_run(run_id):
        raise HTTPException(404, "run not found")
    return await replies_svc.monitor(run_id=run_id)


@router.post("/runs/{run_id}/pause")
async def pause(run_id: int) -> dict[str, Any]:
    return {"paused": orchestrator.pause_run()}


@router.post("/runs/{run_id}/resume")
async def resume(run_id: int) -> dict[str, Any]:
    return {"resumed": orchestrator.resume_run()}


@router.get("/runs/{run_id}/events")
async def run_events(run_id: int) -> StreamingResponse:
    return StreamingResponse(events.sse_stream(run_id),
                             media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})


@router.get("/events")
async def all_events() -> StreamingResponse:
    return StreamingResponse(events.sse_stream(None),
                             media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})


@router.get("/activity")
async def activity(limit: int = Query(80, le=400)) -> dict[str, Any]:
    rows = query("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
    out = []
    for r in rows:
        d = dict(r)
        if d.get("data"):
            try:
                d["data"] = json.loads(d["data"])
            except Exception:  # noqa: BLE001
                pass
        out.append(d)
    return {"events": out}


# --- export ------------------------------------------------------------------
@router.get("/export/leads.csv")
async def export_leads() -> StreamingResponse:
    rows = lead_svc.list_leads(limit=100000)
    buf = io.StringIO()
    fields = ["id", "username", "full_name", "city", "icp_segment", "qualification",
              "qualification_reason", "status", "followers", "posts", "profile_url",
              "source_hashtag", "last_contacted_at", "first_seen_at"]
    w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]), media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="leads_{now_iso()[:10]}.csv"'})
