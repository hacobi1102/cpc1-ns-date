"""Local dashboard sessions with expiry, password revocation and bounded attempts."""
import hashlib
import hmac
import os
import secrets
import sqlite3
import logging
from contextlib import closing, contextmanager
import threading
import time
from collections import OrderedDict, deque
from urllib.parse import urlsplit
from fastapi import Request
from core.config import load_settings
from core import config as cfg
from dotenv import dotenv_values

COOKIE_NAME = "cpc1_ns_session"
SESSION_TTL = 30 * 24 * 60 * 60
WINDOW = 300
MAX_FAILURES = 8
MAX_GLOBAL_FAILURES = 100
_lock = threading.RLock()
_logger = logging.getLogger(__name__)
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

class SessionStoreError(RuntimeError):
    """Session store unavailable; refuse auth rather than bypass it."""


def _session_path():
    return cfg.DATA_DIR / ".auth_sessions.sqlite3"


def _session_key():
    path = cfg.DATA_DIR / ".auth_session_key"
    cfg.DATA_DIR.mkdir(parents=True,exist_ok=True)
    if not path.exists():
        try:
            fd = os.open(path,os.O_WRONLY | os.O_CREAT | os.O_EXCL,0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd,"wb") as f:
                f.write(secrets.token_bytes(32))
                f.flush()
                os.fsync(f.fileno())
    key = path.read_bytes()
    if len(key) != 32:
        raise SessionStoreError("Invalid session key.")
    return key


def _fingerprint(role):
    value = _password(role)
    return hmac.new(_session_key(), (role + "\0" + value).encode(), hashlib.sha256).digest() if value else None


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest() if isinstance(token,str) and 20 <= len(token) <= 128 else None


@contextmanager
def _db():
    path = _session_path()
    try:
        path.parent.mkdir(parents=True,exist_ok=True)
        if not path.exists():
            try:
                fd=os.open(path,os.O_WRONLY | os.O_CREAT | os.O_EXCL,0o600)
                os.close(fd)
            except FileExistsError:
                pass
        with closing(sqlite3.connect(path, timeout=5)) as connection, connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS sessions
                (token_hash TEXT PRIMARY KEY, role TEXT NOT NULL CHECK(role IN ('admin','viewer')),
                 expires_at REAL NOT NULL, credential_tag BLOB NOT NULL)""")
            connection.execute("CREATE INDEX IF NOT EXISTS idx_sessions_expiry ON sessions(expires_at)")
            yield connection
    except (OSError,sqlite3.Error) as exc:
        raise SessionStoreError("Session storage unavailable.") from exc


def token_from(request: Request):
    header = request.headers.get("authorization","")
    if header.startswith("Bearer "):
        return header[7:].strip()
    return request.cookies.get(COOKIE_NAME, "")


def role_from(request: Request):
    hashed = _token_hash(token_from(request))
    if not hashed or not _session_path().is_file():
        return None
    with _lock:
        try:
            with _db() as db:
                record = db.execute("SELECT role,expires_at,credential_tag FROM sessions WHERE token_hash=?",(hashed,)).fetchone()
                if not record:
                    return None
                role, expiry, fingerprint = record
                current = _fingerprint(role)
                if expiry <= time.time():
                    db.execute("DELETE FROM sessions WHERE token_hash=?",(hashed,))
                    return None
                if not current or not hmac.compare_digest(fingerprint,current):
                    # Password change invalidates all older sessions of this role.
                    if not current:
                        db.execute("DELETE FROM sessions WHERE role=?",(role,))
                    else:
                        db.execute("DELETE FROM sessions WHERE role=? AND credential_tag<>?",(role,current))
                    return None
                return role
        except (SessionStoreError,OSError):
            _logger.warning("Session storage unavailable; rejected request.")
            return None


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
        token = secrets.token_urlsafe(32)
        previous = _token_hash(token_from(request))
        tag = _fingerprint(role)
        if not tag:
            return None,None,False
        expires = time.time()+SESSION_TTL
        with _db() as db:
            db.execute("DELETE FROM sessions WHERE expires_at<=?",(time.time(),))
            db.execute("DELETE FROM sessions WHERE role=? AND credential_tag<>?",(role,tag))
            if previous:
                db.execute("DELETE FROM sessions WHERE token_hash=?",(previous,))
            db.execute("INSERT INTO sessions(token_hash,role,expires_at,credential_tag) VALUES(?,?,?,?)",(_token_hash(token),role,expires,tag))
            db.execute("DELETE FROM sessions WHERE token_hash IN (SELECT token_hash FROM sessions ORDER BY expires_at DESC LIMIT -1 OFFSET 1024)")
        return role,token,False


def revoke(request):
    hashes = {_token_hash(token_from(request)),_token_hash(request.cookies.get(COOKIE_NAME,""))}
    hashes.discard(None)
    if not hashes or not _session_path().exists():
        return
    with _lock, _db() as db:
        for hashed in hashes:
            db.execute("DELETE FROM sessions WHERE token_hash=?",(hashed,))


def revoke_role(role):
    if not _session_path().exists():
        return
    with _lock, _db() as db:
        db.execute("DELETE FROM sessions WHERE role=?",(role,))


def _secure(request):
    from core import sso
    if sso.enabled() and sso.origin_for(request):
        return sso.secure(request)
    return request.url.scheme == "https" or os.getenv("CPC1_COOKIE_SECURE") == "1"


def set_cookie(response, request, token):
    response.set_cookie(COOKIE_NAME,token,max_age=SESSION_TTL,httponly=True,secure=_secure(request),samesite="lax",path="/")


def clear_cookie(response, request):
    response.delete_cookie(COOKIE_NAME,path="/",secure=_secure(request),httponly=True,samesite="lax")


def same_origin(request):
    # Lax cookies permit safe top-level links from Service Manager.
    # Unsafe methods still require an exact same-origin request. This also
    # rejects same-site sibling origins.
    origin = request.headers.get("origin") or request.headers.get("referer")
    if not origin:
        return not request.cookies.get(COOKIE_NAME) and request.headers.get("sec-fetch-site","") not in ("cross-site","same-site")
    parsed = urlsplit(origin)
    return parsed.scheme in ("http","https") and parsed.netloc.lower() == request.headers.get("host","").lower()
