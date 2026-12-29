"""SDK gọn nhẹ (chỉ dùng thư viện chuẩn Python) để các app *.kdcpc1.com nối vào id.kdcpc1.com."""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import os
from concurrent.futures import Future, TimeoutError
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable


SDK_VERSION = "1.2.0"
_MAX_SESSION_CACHE = 15


class SSOVerificationUnavailable(Exception):
    """Chưa thể xác minh. Từ chối yêu cầu hiện tại và giữ phiên để thử lại."""


def remaining_seconds(user: dict[str, Any]) -> int:
    """Số giây còn lại để đặt Max-Age từ kết quả verify_token, không gia hạn phiên."""
    return max(0, int(user["expires_at"] - time.time()))


def _strip_host_port(host: str | None) -> str:
    if not host:
        return ""
    s = host.strip().lower()
    if s.startswith("["):
        if "]" in s:
            return s[1:s.index("]")]
        return s.lstrip("[")
    if s.count(":") == 1:
        return s.split(":", 1)[0]
    return s


def is_private_or_local_host(host: str | None) -> bool:
    h = _strip_host_port(host)
    if not h:
        return False
    if h in ("localhost", "127.0.0.1", "::1"):
        return True
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        return False
    return bool((ip.is_private or ip.is_loopback) and not (ip.is_unspecified or ip.is_multicast or ip.is_reserved))


def resolve_portal_url_for_host(
    request_host: str | None,
    public_portal_url: str,
    lan_portal_url: str = "auto",
    default_lan_port: int = 3680,
) -> str:
    """Tự động chọn URL cổng SSO cho trình duyệt: *.kdcpc1.com -> public_portal_url, IP LAN/localhost -> cổng LAN."""
    pub = public_portal_url.strip().rstrip("/")
    host_only = _strip_host_port(request_host)
    lan_cfg = (lan_portal_url or "").strip()
    if not host_only or not is_private_or_local_host(host_only) or lan_cfg.lower() == "off":
        return pub
    low = lan_cfg.lower()
    if not lan_cfg or low == "auto":
        pub_p = urllib.parse.urlparse(pub)
        if is_private_or_local_host(pub_p.hostname):
            port = pub_p.port or default_lan_port
            if (pub_p.hostname or "").lower() == host_only:
                return pub
            return f"{pub_p.scheme or 'http'}://{host_only}:{port}"
        return f"http://{host_only}:{default_lan_port}"
    if low.startswith("auto:") or lan_cfg.startswith(":"):
        port_str = lan_cfg.split(":", 1)[1].strip()
        if port_str.isdigit() and 1 <= int(port_str) <= 65535:
            return f"http://{host_only}:{int(port_str)}"
        return pub
    if low.startswith(("http://", "https://")):
        return lan_cfg.rstrip("/")
    return pub


_DIRECTORY_SIG_PREFIX = b"kdcpc1_dir_v1:"


def _b64u_enc(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64u_dec(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _allows_app(allowed: Any, app_slug: str | None) -> bool:
    if not app_slug:
        return True
    if allowed == "*":
        return True
    if allowed is None:
        return False
    target = app_slug.strip().lower()
    if isinstance(allowed, str):
        s = allowed.strip().lower()
        if not s or s == "none":
            return False
        if s == "*":
            return True
        items = {x.strip().lower() for x in s.split(",") if x.strip() and x.strip().lower() != "none"}
        return "*" in items or target in items
    if isinstance(allowed, (list, tuple, set)):
        norm = {str(x).strip().lower() for x in allowed if str(x).strip() and str(x).strip().lower() != "none"}
        if not norm:
            return False
        return "*" in norm or target in norm
    return False


class KDCPC1SSOClient:
    """Xác minh phiên KDCPC1 ID. Phiên thiết bị cần /api/verify, cache tối đa 15 giây."""

    _MAX_CACHE_SIZE = 1024

    def __init__(
        self,
        portal_url: str,
        shared_secret: str,
        app_slug: str | None = None,
        cookie_name: str = "kdcpc1_sso",
        verify_ttl: int = 60,
        offline_fallback: bool = True,
        verify_transport: Callable[[str, str | None], tuple[int, dict[str, Any]]] | None = None,
        verify_url: str | None = None,
        fallback_verify_url: str | None = None,
        directory_transport: Callable[[str, bool], tuple[int, dict[str, Any]]] | None = None,
        raise_unavailable: bool = False,
    ) -> None:
        self.raise_unavailable = raise_unavailable
        self.portal_url = portal_url.strip().rstrip("/")
        self.verify_url = (verify_url or portal_url).strip().rstrip("/")
        if fallback_verify_url is not None:
            self.fallback_verify_url = fallback_verify_url.strip().rstrip("/") or None
        elif self.verify_url.lower().startswith("https://") and not is_private_or_local_host(
            urllib.parse.urlparse(self.verify_url).hostname
        ):
            self.fallback_verify_url = "http://127.0.0.1:3680"
        else:
            self.fallback_verify_url = None
        self.shared_secret = shared_secret.encode("utf-8")
        self.app_slug = app_slug.strip().lower() if app_slug else None
        self.cookie_name = cookie_name
        self.verify_ttl = max(0, int(verify_ttl))
        # Legacy tokens without sid keep the original behavior unless strict verification is requested.
        self.strict = raise_unavailable or os.getenv("CPC1_SSO_STRICT_VERIFY", "0").strip() == "1"
        if self.strict:
            self.verify_ttl = min(self.verify_ttl, _MAX_SESSION_CACHE)
        self.offline_fallback = offline_fallback and not self.strict
        self._pending: dict[str, Future] = {}
        self._verify_transport = verify_transport
        self._directory_transport = directory_transport
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._lock = threading.Lock()

    def clear_cache(self, token: str | None = None) -> None:
        with self._lock:
            if token is None:
                self._cache.clear()
                self._pending.clear()
            else:
                self._pending.pop(token, None)
                self._cache.pop(token, None)

    def verify_token_local(self, token: str | None) -> dict[str, Any] | None:
        """Chỉ kiểm tra chữ ký, hạn và quyền ghi trong vé. Dùng verify_token để kiểm tra thu hồi."""
        if not token or "." not in token:
            return None
        try:
            raw_b64, sig_b64 = token.split(".", 1)
            sig_raw = hmac.new(self.shared_secret, raw_b64.encode("ascii"), hashlib.sha256).digest()
            expected = base64.urlsafe_b64encode(sig_raw).rstrip(b"=").decode("ascii")
            if not hmac.compare_digest(sig_b64, expected):
                return None
            payload = json.loads(_b64u_dec(raw_b64).decode("utf-8"))
            if not isinstance(payload, dict):
                return None
            if payload.get("typ") is not None:
                return None
            if not str(payload.get("uid") or "").strip():
                return None
            if int(payload.get("exp") or 0) <= int(time.time()):
                return None
            if not _allows_app(payload.get("apps"), self.app_slug):
                return None
            if "sid" in payload and (not isinstance(payload["sid"], str) or len(payload["sid"]) != 32):
                return None
            return {
                "uid": payload.get("uid"),
                "expires_at": int(payload["exp"]),
                "sid": payload.get("sid"),
                "username": payload.get("sub", ""),
                "employee_code": payload.get("emp", ""),
                "full_name": payload.get("name", ""),
                "email": payload.get("email", ""),
                "phone": payload.get("phone", ""),
                "department": payload.get("dept", ""),
                "title": payload.get("title", ""),
                "is_admin": bool(payload.get("admin", False)),
                "allowed_apps": payload.get("apps", "*"),
                "token_version": int(payload.get("tv") or 1),
            }
        except Exception:
            return None

    def _request_verify(self, base_url: str, token: str) -> tuple[int, dict[str, Any]]:
        url = f"{base_url}/api/verify"
        if self.app_slug:
            url += "?" + urllib.parse.urlencode({"app": self.app_slug})
        req = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "User-Agent": f"KDCPC1-SSO-SDK/{SDK_VERSION}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                if not isinstance(body, dict) or "valid" not in body:
                    raise urllib.error.URLError("Invalid non-SSO JSON response")
                return resp.status, body
        except urllib.error.HTTPError as exc:
            if exc.code >= 500:
                raise urllib.error.URLError(f"SSO upstream HTTP {exc.code}") from exc
            try:
                body = json.loads(exc.read().decode("utf-8"))
            except Exception as parse_exc:
                raise urllib.error.URLError(f"Non-JSON HTTP {exc.code} from intermediate proxy") from parse_exc
            if not isinstance(body, dict) or "valid" not in body:
                raise urllib.error.URLError(f"Non-SSO HTTP {exc.code} payload from intermediate proxy")
            return exc.code, body

    def _call_portal_verify(self, token: str) -> tuple[int, dict[str, Any]]:
        if self._verify_transport is not None:
            return self._verify_transport(token, self.app_slug)
        try:
            return self._request_verify(self.verify_url, token)
        except Exception:
            if self.fallback_verify_url and self.fallback_verify_url != self.verify_url:
                return self._request_verify(self.fallback_verify_url, token)
            raise

    def verify_token(self, token: str | None) -> dict[str, Any] | None:
        """Share one in-flight Verify per token. Never hold the cache lock during I/O."""
        local_user = self.verify_token_local(token)
        if not local_user or not token:
            return None
        # A device can be revoked independently of its signed expiry and token version.
        managed = local_user.get("sid") is not None
        ttl = min(self.verify_ttl, _MAX_SESSION_CACHE) if managed else self.verify_ttl
        if not ttl and not self.strict and not managed:
            return local_user

        now = time.monotonic()
        with self._lock:
            cached = self._cache.get(token)
            if cached and cached[0] > now:
                return dict(cached[1])
            self._cache.pop(token, None)
            pending = self._pending.get(token)
            leader = pending is None
            if leader:
                pending = self._pending[token] = Future()

        if not leader:
            try:
                info = pending.result(timeout=5)
            except TimeoutError:
                if self.raise_unavailable:
                    raise SSOVerificationUnavailable() from None
                return None
            return dict(info) if info and self.verify_token_local(token) else None

        info = None
        confirmed = unavailable = False
        try:
            try:
                status, body = self._call_portal_verify(token)
            except Exception:
                unavailable = True
                if self.offline_fallback and not managed:
                    info = local_user
            else:
                if status in (408, 429) or status >= 500:
                    unavailable = True
                elif status == 200:
                    if not isinstance(body, dict) or not isinstance(body.get("valid"), bool):
                        unavailable = True
                    elif body["valid"]:
                        remote = body.get("user", local_user)
                        if isinstance(remote, dict) and str(remote.get("uid")) == str(local_user["uid"]):
                            info = dict(remote)
                            # /api/verify returns the current profile. Only the signed
                            # ticket defines the browser session and its absolute deadline.
                            for key in ("expires_at", "sid"):
                                if key in local_user:
                                    info[key] = local_user[key]
                            confirmed = True
        finally:
            with self._lock:
                if self._pending.get(token) is not pending:
                    info = None
                    unavailable = False
                else:
                    del self._pending[token]
                    if confirmed:
                        finished = time.monotonic()
                        deadline = now + ttl
                        if (managed or self.strict) and finished - now >= _MAX_SESSION_CACHE:
                            info = None
                            unavailable = True
                        elif ttl and finished < deadline:
                            if len(self._cache) >= self._MAX_CACHE_SIZE:
                                self._cache.pop(next(iter(self._cache)))
                            self._cache[token] = (deadline, info)
                        elif ttl and not (managed or self.strict):
                            info = None
            if unavailable and self.raise_unavailable:
                pending.set_exception(SSOVerificationUnavailable())
            else:
                pending.set_result(info)
        if unavailable and self.raise_unavailable:
            raise SSOVerificationUnavailable()
        return dict(info) if info and self.verify_token_local(token) else None

    def verify_fastapi_request(self, request: Any) -> dict[str, Any] | None:
        tok = request.cookies.get(self.cookie_name)
        if not tok:
            auth = request.headers.get("authorization", "")
            if auth.lower().startswith("bearer "):
                tok = auth[7:].strip()
        return self.verify_token(tok)

    def login_url(self, return_to: str, portal_url: str | None = None) -> str:
        base = (portal_url or self.portal_url).strip().rstrip("/")
        params: dict[str, str] = {"return_to": return_to}
        if self.app_slug:
            params["app"] = self.app_slug
        return f"{base}/sso/authorize?" + urllib.parse.urlencode(params)

    def logout_url(self, return_to: str | None = None, portal_url: str | None = None) -> str:
        base = (portal_url or self.portal_url).strip().rstrip("/")
        if not return_to:
            return f"{base}/logout"
        return f"{base}/logout?" + urllib.parse.urlencode({"return_to": return_to})

    def issue_directory_token(self, app_slug: str | None = None, ttl: int = 60) -> str:
        """Tạo vé dịch vụ ngắn hạn (tách miền chữ ký _DIRECTORY_SIG_PREFIX) để gọi GET /api/directory/users."""
        target = (app_slug or self.app_slug or "").strip().lower()
        if not target or target == "none":
            raise ValueError("Cần khai báo app_slug hợp lệ để đồng bộ danh bạ user từ SSO.")
        now = int(time.time())
        max_age = max(1, min(int(ttl), 300))
        payload = {
            "typ": "directory_sync",
            "app": target,
            "iat": now,
            "exp": now + max_age,
        }
        raw_b64 = _b64u_enc(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
        sig = _b64u_enc(hmac.new(self.shared_secret, _DIRECTORY_SIG_PREFIX + raw_b64.encode("ascii"), hashlib.sha256).digest())
        return f"{raw_b64}.{sig}"

    def _request_directory(
        self,
        base_url: str,
        app_slug: str,
        svc_token: str,
        include_inactive: bool,
        after_uid: int = 0,
    ) -> tuple[int, dict[str, Any]]:
        params = {"app": app_slug, "include_inactive": "1" if include_inactive else "0"}
        params.update(page_size="500", after_uid=str(after_uid))
        url = f"{base_url}/api/directory/users?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {svc_token}",
                "Accept": "application/json",
                "User-Agent": f"KDCPC1-SSO-SDK/{SDK_VERSION}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                if not isinstance(body, dict) or "ok" not in body:
                    raise urllib.error.URLError("Invalid non-SSO directory JSON response")
                return resp.status, body
        except urllib.error.HTTPError as exc:
            if exc.code >= 500:
                raise urllib.error.URLError(f"SSO directory upstream HTTP {exc.code}") from exc
            try:
                body = json.loads(exc.read().decode("utf-8"))
            except Exception as parse_exc:
                raise urllib.error.URLError(f"Non-JSON HTTP {exc.code} from intermediate proxy") from parse_exc
            if not isinstance(body, dict) or "ok" not in body:
                raise urllib.error.URLError(f"Non-SSO directory HTTP {exc.code} payload from intermediate proxy")
            return exc.code, body

    def _call_portal_directory(self, app_slug: str, include_inactive: bool) -> tuple[int, dict[str, Any]]:
        if self._directory_transport is not None:
            return self._directory_transport(app_slug, include_inactive)
        cursor = 0
        users = []
        while True:
            svc_token = self.issue_directory_token(app_slug=app_slug)
            try:
                status, body = self._request_directory(self.verify_url, app_slug, svc_token, include_inactive, cursor)
            except Exception:
                if not self.fallback_verify_url or self.fallback_verify_url == self.verify_url:
                    raise
                status, body = self._request_directory(self.fallback_verify_url, app_slug, svc_token, include_inactive, cursor)
            if status != 200 or not body.get("ok") or not isinstance(body.get("users"), list):
                return status, body
            users.extend(body["users"])
            next_cursor = body.get("next_after_uid")
            if next_cursor is None:
                return status, dict(body, users=users, count=len(users))
            if not isinstance(next_cursor, int) or next_cursor <= cursor:
                raise ValueError("Invalid SSO directory cursor")
            cursor = next_cursor

    def fetch_directory_users(
        self,
        include_inactive: bool = False,
        app_slug: str | None = None,
    ) -> list[dict[str, Any]]:
        """Kéo danh sách nhân sự được cấp quyền vào app_slug từ Cổng SSO để Admin App con import/phân quyền trước."""
        target = (app_slug or self.app_slug or "").strip().lower()
        if not target or target == "none":
            raise ValueError("Cần khai báo app_slug hợp lệ để kéo danh bạ user từ SSO.")
        status, body = self._call_portal_directory(target, bool(include_inactive))
        if status == 200 and body.get("ok") and isinstance(body.get("users"), list):
            return [dict(u) for u in body["users"] if isinstance(u, dict)]
        reason = body.get("reason") if isinstance(body, dict) else str(body)
        raise RuntimeError(f"Đồng bộ danh bạ SSO thất bại (HTTP {status}): {reason}")
