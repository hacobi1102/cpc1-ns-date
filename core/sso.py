"""KDCPC1 ID v1.2 adapter. No app-side user registry or SSO session database."""
from functools import lru_cache
import os
import secrets
import hmac
import re
from urllib.parse import urlsplit, urlencode
from dotenv import dotenv_values
from fastapi.responses import RedirectResponse
from core import config as cfg
from sdk.kdcpc1_sso import KDCPC1SSOClient, SSOVerificationUnavailable, remaining_seconds, resolve_portal_url_for_host, _allows_app, is_private_or_local_host

HANDOFF_COOKIE = "cpc1_ns_sso"
STATE_COOKIE = "cpc1_ns_sso_state"
PAUSE_COOKIE = "cpc1_ns_sso_paused"

@lru_cache(maxsize=1)
def _local_env():
    path = cfg.BASE_DIR / ".env"
    return dotenv_values(path, interpolate=False) if path.is_file() else {}

def setting(key, default=""):
    return str(os.environ.get(key, _local_env().get(key, default)) or "").strip()

def enabled():
    return setting("SSO_ENABLED", "0") == "1"

def _origin(value):
    try:
        u = urlsplit(value)
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or u.path not in ("", "/") or u.query or u.fragment:
            return None
        return f"{u.scheme}://{u.netloc.lower()}"
    except ValueError:
        return None

def public_origin():
    return _origin(setting("SSO_PUBLIC_ORIGIN", "https://han.kdcpc1.com"))

def origin_for(request):
    # Only preconfigured origins may receive a callback. Never reflect arbitrary Host/Forwarded-Host.
    host = request.headers.get("host", "").lower()
    public = public_origin()
    if public and urlsplit(public).netloc == host:
        return public
    for value in setting("SSO_LAN_ORIGINS").split(","):
        origin = _origin(value.strip())
        if origin and urlsplit(origin).netloc == host and is_private_or_local_host(urlsplit(origin).hostname):
            return origin
    return None

def secure(request):
    origin = origin_for(request)
    return bool(origin and origin.startswith("https://"))

@lru_cache(maxsize=8)
def _make_client(portal, secret, slug, internal, name):
    return KDCPC1SSOClient(portal, secret, slug, cookie_name=name, verify_ttl=15,
                          offline_fallback=False, verify_url=internal or None,
                          fallback_verify_url=portal if internal else "", raise_unavailable=True)

def client():
    if not enabled():
        return None
    portal = _origin(setting("SSO_PORTAL_URL", "https://id.kdcpc1.com"))
    slug = setting("SSO_APP_SLUG", "ton-kho-han").lower()
    secret = setting("SSO_SHARED_SECRET")
    internal = setting("SSO_INTERNAL_URL")
    if not portal or not portal.startswith("https://") or len(secret.encode("utf-8")) < 32 or not re.fullmatch(r"[a-z0-9_-]{2,64}", slug) or slug == "none":
        return None
    if internal and not _origin(internal):
        return None
    return _make_client(portal, secret, slug, internal, setting("SSO_COOKIE_NAME", "kdcpc1_sso"))

def portal_for(request, sso):
    origin = origin_for(request)
    if not origin:
        return None
    if origin == public_origin():
        return sso.portal_url
    portal = resolve_portal_url_for_host(urlsplit(origin).netloc, sso.portal_url, setting("SSO_LAN_PORTAL_URL", "off"))
    return _origin(portal)

def ticket(request, sso):
    if not origin_for(request):
        return ""
    if origin_for(request) == public_origin():
        return request.cookies.get(sso.cookie_name, "")
    return request.cookies.get(HANDOFF_COOKIE, "") or request.cookies.get(sso.cookie_name, "")

def verify(sso, tok):
    user = sso.verify_token(tok)
    if not user or not remaining_seconds(user) or not str(user.get("uid") or ""):
        return None
    if not _allows_app(user.get("allowed_apps"), sso.app_slug):
        return None
    return user

def role(user):
    allowed = {x.strip() for x in setting("SSO_ADMIN_UIDS").split(",") if x.strip()}
    return "admin" if str(user["uid"]) in allowed else "viewer"

def role_from(request):
    sso = client()
    if not sso or request.cookies.get(PAUSE_COOKIE) or request.query_params.get("local") == "1":
        return None
    tok = ticket(request, sso)
    user = verify(sso, tok) if tok else None
    return role(user) if user else None

def login_start(request, switch=False):
    sso = client()
    origin = origin_for(request)
    portal = portal_for(request, sso) if sso else None
    if not sso or not origin or not portal:
        return RedirectResponse("/login?local=1&error=sso_config", status_code=303)
    state = secrets.token_urlsafe(32)
    cb = origin + "/auth/sso/callback?" + urlencode({"state": state})
    url = (portal + "/login?" + urlencode({"return_to": cb, "app": sso.app_slug, "switch": "1"})) if switch else sso.login_url(cb, portal_url=portal)
    resp = RedirectResponse(url, status_code=303)
    resp.set_cookie(STATE_COOKIE, state, max_age=300, httponly=True, secure=secure(request), samesite="lax", path="/")
    resp.headers.update({"Cache-Control":"no-store", "Referrer-Policy":"no-referrer"})
    return resp

def callback(request):
    sso = client()
    origin = origin_for(request)
    state = request.query_params.get("state", "")
    expected = request.cookies.get(STATE_COOKIE, "")
    # Login-CSRF protection. A cookie shared by the central portal is accepted normally,
    # but handoff is only accepted on an initiated flow with the matching nonce.
    if not sso or not origin or not expected or not state or not hmac.compare_digest(state, expected):
        return RedirectResponse("/login?local=1&error=sso_invalid", status_code=303)
    handoff = request.query_params.get("sso_token", "")
    if handoff and origin == public_origin():
        return RedirectResponse("/login?local=1&error=sso_invalid", status_code=303)
    tok = handoff or ticket(request, sso)
    try:
        user = verify(sso, tok) if tok else None
    except SSOVerificationUnavailable:
        return RedirectResponse("/login?local=1&error=sso_unavailable", status_code=303)
    if not user:
        return RedirectResponse("/login?local=1&error=sso_invalid", status_code=303)
    from core import auth
    try:
        auth.revoke(request)
    except auth.SessionStoreError:
        return RedirectResponse("/login?local=1&error=sso_unavailable", status_code=303)
    resp = RedirectResponse("/", status_code=303)
    auth.clear_cookie(resp, request)
    resp.delete_cookie(STATE_COOKIE, path="/", secure=secure(request), httponly=True, samesite="lax")
    resp.delete_cookie(PAUSE_COOKIE, path="/", secure=secure(request), httponly=True, samesite="lax")
    if handoff:
        resp.set_cookie(HANDOFF_COOKIE, handoff, max_age=remaining_seconds(user), httponly=True, secure=secure(request), samesite="lax", path="/")
    return resp

def logout_response(request, *, as_json=False):
    from fastapi.responses import JSONResponse
    sso = client()
    origin = origin_for(request)
    portal = portal_for(request, sso) if sso else None
    tok = ticket(request, sso) if sso else ""
    if sso and tok:
        sso.clear_cache(tok)
    # A local logout suppresses auto sign-in even if the portal is unavailable.
    target = "/login?local=1" if sso else "/login"
    if sso and tok and not getattr(request.state, "local_role", None) and portal and origin:
        target = sso.logout_url(origin + "/login?local=1", portal_url=portal)
    resp = JSONResponse({"success":True}) if as_json else RedirectResponse(target, status_code=303)
    if sso:
        resp.set_cookie(PAUSE_COOKIE, "1", max_age=30*24*60*60, secure=secure(request), httponly=True, samesite="lax", path="/")
        for name in (STATE_COOKIE, HANDOFF_COOKIE):
            resp.delete_cookie(name, path="/", secure=secure(request), httponly=True, samesite="lax")
    return resp

def csrf_ok(request):
    origin = origin_for(request)
    if not origin:
        return False
    raw = request.headers.get("origin")
    if raw and raw != "null":
        return raw.rstrip("/").lower() == origin.lower()
    referer = request.headers.get("referer")
    if referer:
        parsed = urlsplit(referer)
        return f"{parsed.scheme}://{parsed.netloc}".lower() == origin.lower()
    return request.headers.get("sec-fetch-site", "").lower() == "same-origin"
