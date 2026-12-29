"""Local dashboard sessions with expiry, password revocation and bounded attempts."""
import hashlib
import hmac
import os
import secrets
import threading
import time
from collections import OrderedDict, deque
from urllib.parse import urlsplit
from fastapi import Request
from core.config import load_settings
from core import config as cfg
from dotenv import dotenv_values

COOKIE_NAME = "cpc1_ns_session"
SESSION_TTL = 8 * 60 * 60
WINDOW = 300
MAX_FAILURES = 8
MAX_GLOBAL_FAILURES = 100
_lock = threading.RLock()
_key = secrets.token_bytes(32)
_sessions = OrderedDict()
_attempts = OrderedDict()
_global_failures = deque()

def _password(role):
    if role == "admin":
        value = load_settings().get("admin_password", "")
    else:
        # Machine/service environment takes precedence; project .env is local-only.
        value = os.getenv("VIEWER_PASSWORD")
        if value is None:
            local_env = cfg.BASE_DIR / ".env"
            value = dotenv_values(local_env, interpolate=False).get("VIEWER_PASSWORD", "") if local_env.is_file() else ""
    # No default credential. Existing deliberately configured local password remains valid.
    return value if isinstance(value, str) and value and value.lower() != "admin" else ""

def _fingerprint(role):
    value = _password(role)
    return hmac.new(_key, (role + "\0" + value).encode(), hashlib.sha256).digest() if value else None

def token_from(request: Request):
    header = request.headers.get("authorization","")
    if header.startswith("Bearer "):
        return header[7:].strip()
    return request.cookies.get(COOKIE_NAME, "")

def role_from(request: Request):
    token = token_from(request)
    with _lock:
        record = _sessions.get(token)
        if not record:
            return None
        role, expiry, fingerprint = record
        current = _fingerprint(role)
        if expiry <= time.monotonic() or not current or not hmac.compare_digest(fingerprint,current):
            _sessions.pop(token,None)
            return None
        return role

def _prune(queue, now):
    while queue and now - queue[0] >= WINDOW:
        queue.popleft()

def authenticate(request: Request, password: str, *, admin_only=False):
    peer = request.client.host if request.client else "unknown"
    now = time.monotonic()
    with _lock:
        _prune(_global_failures, now)
        failures = _attempts.setdefault(peer,deque())
        _attempts.move_to_end(peer)
        _prune(failures,now)
        if len(failures) >= MAX_FAILURES or len(_global_failures) >= MAX_GLOBAL_FAILURES:
            return None, None, True
        role = None
        for candidate in ("admin",) if admin_only else ("admin","viewer"):
            expected = _password(candidate)
            if expected and len(password) <= 512 and hmac.compare_digest(password.encode(),expected.encode()):
                role = candidate
                break
        if not role:
            failures.append(now)
            _global_failures.append(now)
            while len(_attempts)>1024:
                _attempts.popitem(last=False)
            return None,None,False
        _attempts.pop(peer,None)
        _sessions.pop(token_from(request),None)
        token = secrets.token_urlsafe(32)
        _sessions[token]=(role,now+SESSION_TTL,_fingerprint(role))
        while len(_sessions)>1024:
            _sessions.popitem(last=False)
        return role,token,False

def revoke(request):
    with _lock:
        _sessions.pop(token_from(request),None)

def set_cookie(response, request, token):
    secure = request.url.scheme == "https" or os.getenv("CPC1_COOKIE_SECURE") == "1"
    response.set_cookie(COOKIE_NAME,token,max_age=SESSION_TTL,httponly=True,secure=secure,samesite="lax",path="/")

def same_origin(request):
    # Lax cookies permit safe top-level links from Service Manager.
    # Unsafe methods still require an exact same-origin request. This also
    # rejects same-site sibling origins.
    origin = request.headers.get("origin") or request.headers.get("referer")
    if not origin:
        return not request.cookies.get(COOKIE_NAME) and request.headers.get("sec-fetch-site","") not in ("cross-site","same-site")
    parsed = urlsplit(origin)
    return parsed.scheme in ("http","https") and parsed.netloc.lower() == request.headers.get("host","").lower()
