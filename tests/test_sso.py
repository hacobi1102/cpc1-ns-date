"""Synthetic Hybrid SSO regression tests; no real identity portal or inventory."""
import time, json, base64, hashlib, hmac
from urllib.parse import urlsplit, parse_qs
import pytest
from fastapi.testclient import TestClient
from core import sso, auth, config as cfg
from sdk.kdcpc1_sso import KDCPC1SSOClient
from tests.test_security_and_api import setup
import app as web

SECRET="synthetic-for-tests-only-0123456789abcdef"
PUBLIC="https://han.kdcpc1.com"
LAN="http://192.168.3.64:8002"

def signed(uid="42", apps="ns-date", exp=None, admin=False):
    raw=base64.urlsafe_b64encode(json.dumps({"uid":uid,"sub":"synthetic","apps":apps,
          "exp": exp or int(time.time())+3600,"sid":"a"*32,"admin":admin}).encode()).rstrip(b"=").decode()
    sig=base64.urlsafe_b64encode(hmac.new(SECRET.encode(),raw.encode(),hashlib.sha256).digest()).rstrip(b"=").decode()
    return raw+"."+sig

@pytest.fixture
def configured(setup,monkeypatch):
    for key,value in {"SSO_ENABLED":"1","SSO_PUBLIC_ORIGIN":PUBLIC,"SSO_ADMIN_UIDS":"7",
                      "SSO_LAN_ORIGINS":LAN,"SSO_LAN_PORTAL_URL":"https://id.kdcpc1.com",
                      "SSO_APP_SLUG":"ns-date"}.items():monkeypatch.setenv(key,value)
    sso._local_env.cache_clear()
    state={"status":200,"valid":True}
    def verify(tok,slug):
        assert slug=="ns-date"
        return state["status"], {"valid": state["valid"], "user": sdk.verify_token_local(tok)}
    sdk=KDCPC1SSOClient("https://id.kdcpc1.com",SECRET,"ns-date",verify_ttl=0,
                      raise_unavailable=True,verify_transport=verify)
    monkeypatch.setattr(sso,"client",lambda:sdk)
    return state

def test_viewer_auto_and_admin_denied(configured):
    c=TestClient(web.app,base_url=PUBLIC)
    c.cookies.set("kdcpc1_sso",signed(admin=True))
    assert c.get("/").status_code==200
    assert c.get("/api/auth/status").json()["role"]=="viewer"
    assert c.get("/api/details").status_code==200
    assert c.get("/api/settings").status_code==403
    assert c.post("/api/data/refresh",headers={"Origin":PUBLIC}).status_code==403

def test_admin_uid_only(configured):
    c=TestClient(web.app,base_url=PUBLIC)
    c.cookies.set("kdcpc1_sso",signed(uid="7"))
    assert c.get("/api/auth/status").json()["role"]=="admin"
    assert c.get("/api/settings").status_code==200
    assert c.post("/api/data/refresh",headers={"Origin":"https://evil.kdcpc1.com"}).status_code==403
    assert c.post("/api/data/refresh",headers={"Origin":"http://han.kdcpc1.com"}).status_code==403

@pytest.mark.parametrize("token",[signed(apps="other"),signed(exp=int(time.time())-30),signed()+"x"])
def test_denied_tokens(configured,token):
    c=TestClient(web.app,base_url=PUBLIC)
    c.cookies.set("kdcpc1_sso",token)
    assert c.get("/api/details").status_code==401
    assert c.get("/login").status_code==200

def test_revocation_and_outage_local_rescue(configured):
    c=TestClient(web.app,base_url=PUBLIC)
    c.cookies.set("kdcpc1_sso",signed())
    assert c.get("/api/details").status_code==200
    configured["valid"]=False
    assert c.get("/api/details").status_code==401
    configured.update(status=503,valid=True)
    assert c.get("/api/details").status_code==503
    assert c.get("/login").status_code==200
    assert c.post("/api/auth/login",json={"password":"test-admin-password"},headers={"Origin":PUBLIC}).status_code==200
    assert c.get("/api/auth/status").json()["role"]=="admin"

def test_lan_handoff_and_login_csrf(configured):
    c=TestClient(web.app,base_url=LAN)
    assert c.get("/auth/sso/callback",params={"sso_token":signed()},follow_redirects=False).headers["location"].endswith("sso_invalid")
    r=c.get("/auth/sso/login",follow_redirects=False)
    assert r.status_code==303
    cb=parse_qs(urlsplit(r.headers["location"]).query)["return_to"][0]
    st=parse_qs(urlsplit(cb).query)["state"][0]
    assert cb.startswith(LAN+"/auth/sso/callback?")
    r=c.get("/auth/sso/callback",params={"sso_token":signed(),"state":st},follow_redirects=False)
    assert r.status_code==303 and r.headers["location"]=="/"
    assert "HttpOnly" in r.headers["set-cookie"]
    assert c.get("/api/auth/status").json()["role"]=="viewer"
    assert c.post("/auth/logout",headers={"Origin":LAN},follow_redirects=False).status_code==303
    assert c.get("/api/details").status_code==401

def test_public_logout(configured):
    c=TestClient(web.app,base_url=PUBLIC)
    c.cookies.set("kdcpc1_sso",signed())
    assert c.get("/api/details").status_code==200
    assert c.post("/auth/logout",headers={"Origin":"https://evil.invalid"},follow_redirects=False).status_code==403
    r=c.post("/auth/logout",headers={"Origin":"null","Sec-Fetch-Site":"same-origin"},follow_redirects=False)
    assert r.status_code==303 and r.headers["location"].startswith("https://id.kdcpc1.com/logout?")
    assert c.get("/api/details").status_code==401

def test_unknown_host(configured):
    c=TestClient(web.app,base_url="http://evil.invalid")
    c.cookies.set("kdcpc1_sso",signed())
    assert c.get("/api/details").status_code==401
    assert c.get("/auth/sso/login",follow_redirects=False).headers["location"].endswith("sso_config")
