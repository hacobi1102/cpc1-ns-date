"""HTTP and regression tests. All data, credentials and side effects are synthetic."""
import copy
import io
import json
import os
from pathlib import Path
from unittest.mock import patch
from datetime import date, timedelta
import pandas as pd
import pytest
from fastapi.testclient import TestClient
import app as web
from core import config as cfg, auth
from core.constants import InventoryColumns as C
from services import data_service as ds
from services.inventory_store import publish_inventory

ORIGIN = {"Origin":"http://testserver"}

def book(rows):
    output = io.BytesIO()
    pd.DataFrame(rows).to_excel(output,index=False,engine="openpyxl")
    return output.getvalue()

def row(days=1, upc="001"):
    return {C.ITEM_NAME:"Synthetic",C.UPC_CODE:upc,C.EXPIRATION_DATE:(date.today()+timedelta(days=days)).strftime("%d/%m/%Y"),C.ON_HAND:10,C.AVAILABLE:9}

@pytest.fixture
def setup(tmp_path,monkeypatch):
    for key in ("ADMIN_PASSWORD","VIEWER_PASSWORD","CPC1_COOKIE_SECURE","NETSUITE_PASSWORD","RED_MONTHS","ORANGE_MONTHS","YELLOW_MONTHS"):
        monkeypatch.delenv(key,raising=False)
    monkeypatch.setattr(cfg,"DATA_DIR",tmp_path)
    monkeypatch.setattr(cfg,"BASE_DIR",tmp_path)
    monkeypatch.setattr(cfg,"SETTINGS_FILE",tmp_path/"settings.json")
    monkeypatch.setattr(cfg,"FALLBACK_SETTINGS_FILE",tmp_path/"fallback.json")
    settings=copy.deepcopy(cfg.DEFAULT_SETTINGS)
    settings["admin_password"]="test-admin-password"
    cfg.SETTINGS_FILE.write_text(json.dumps(settings),encoding="utf-8")
    (tmp_path/"report.xlsx").write_bytes(book([row()]))
    with web._data_lock:
        web._df_cache.update(df=None,settings=None,key=None,path="",mtime=0.0)
        web._overview_cache["data"]=None
    with auth._lock:
        auth._attempts.clear(); auth._global_failures.clear()
    with ds._cache_lock: ds._data_cache.clear()
    return tmp_path

@pytest.fixture
def client(setup):
    return TestClient(web.app)

@pytest.fixture
def admin(client):
    r=client.post("/api/auth/login",json={"password":"test-admin-password"},headers=ORIGIN)
    assert r.status_code==200, r.text
    return client

def test_public_login_only(client):
    assert client.get("/",follow_redirects=False).status_code==303
    assert client.get("/login").status_code==200
    for path in ("/api/overview","/api/details","/api/export","/api/short-expiry","/api/filters","/api/settings","/api/scheduler/log"):
        assert client.get(path).status_code==401,path
    assert client.post("/api/data/upload",files={"file":("a.xlsx",book([row()]))}).status_code==401
    assert client.post("/api/data/refresh").status_code==401

def test_admin_flow(admin):
    assert "HttpOnly" in admin.cookies.jar._cookies["testserver.local"]["/"][auth.COOKIE_NAME]._rest
    assert admin.get("/").status_code==200
    assert admin.get("/api/settings").json()["settings"]["admin_password"]=="******"
    assert admin.get("/api/overview").json()["summary"]["total_lots"]==1
    assert admin.get("/api/details").json()["count"]==1
    assert admin.get("/api/filters").status_code==200
    assert admin.get("/api/short-expiry").json()["count"]==1
    assert admin.post("/api/data/refresh",headers=ORIGIN).json()["success"]
    export=admin.get("/api/export")
    assert export.status_code==200
    assert len(pd.read_excel(io.BytesIO(export.content),skiprows=3))==1

def test_viewer_permissions(client,monkeypatch):
    monkeypatch.setenv("VIEWER_PASSWORD","test-viewer-password")
    assert client.post("/api/auth/login",json={"password":"test-viewer-password"},headers=ORIGIN).status_code==200
    assert client.get("/api/details").status_code==200
    assert client.get("/api/export").status_code==200
    assert client.get("/api/settings").status_code==403
    assert client.post("/api/data/upload",headers=ORIGIN,files={"file":("a.xlsx",book([row()]))}).status_code==403
    assert client.post("/api/data/refresh",headers=ORIGIN).status_code==403
    assert client.post("/api/auth/unlock",headers=ORIGIN,json={"password":"test-admin-password"}).status_code==200
    assert client.get("/api/settings").status_code==200

def test_csrf_logout_and_revocation(admin):
    assert admin.post("/api/data/refresh",headers={"Origin":"https://evil.invalid"}).status_code==403
    assert admin.post("/api/data/refresh").status_code==403
    assert admin.post("/api/auth/lock",headers=ORIGIN).status_code==200
    assert admin.get("/api/details").status_code==401
    assert admin.post("/api/auth/login",json={"password":"test-admin-password"},headers=ORIGIN).status_code==200
    cfg.save_settings({"admin_password":"changed-password"})
    assert admin.get("/api/details").status_code==401

def test_expiry_and_rate_limit(client,monkeypatch):
    assert client.post("/api/auth/login",json={"password":"test-admin-password"},headers=ORIGIN).status_code==200
    with auth._db() as db:
        db.execute("UPDATE sessions SET expires_at=0")
    assert client.get("/api/details").status_code==401
    client.cookies.clear()
    for _ in range(auth.MAX_FAILURES):
        assert client.post("/api/auth/login",json={"password":"wrong"},headers=ORIGIN).status_code==401
    assert client.post("/api/auth/login",json={"password":"test-admin-password"},headers=ORIGIN).status_code==429

def test_no_default_password(client):
    cfg.SETTINGS_FILE.write_text('{"admin_password":"admin"}',encoding="utf-8")
    assert client.post("/api/auth/login",json={"password":"admin"},headers=ORIGIN).status_code==401

def test_upload_validation_and_atomic_publish(admin,setup):
    original=(setup/"report.xlsx").read_bytes()
    for fname,content in [("a.txt",b"x"),("a.xlsx",b""),("a.xlsx",b"broken"),("a.xlsx",book([{"wrong":"data"}]))]:
        r=admin.post("/api/data/upload",headers=ORIGIN,files={"file":(fname,content)})
        assert r.status_code==400,r.text
        assert list(setup.glob("*.xlsx"))==[setup/"report.xlsx"]
        assert (setup/"report.xlsx").read_bytes()==original
    good=admin.post("/api/data/upload",headers=ORIGIN,files={"file":("good.xlsx",book([row(),row(upc="002")]))},data={"last_modified":"1"})
    assert good.status_code==200,good.text
    assert good.json()["rows_count"]==2
    assert admin.get("/api/overview").json()["summary"]["total_lots"]==2
    assert admin.get("/api/details").json()["count"]==2

def test_missing_date_and_rollover(admin,setup,monkeypatch):
    r=admin.get("/api/details").json()["items"][0]
    assert r[C.DAYS_REMAINING]==1 and r["alert_level"]=="red"
    # New date without updating original file.
    tomorrow=date.today()+timedelta(days=1)
    monkeypatch.setattr(ds,"get_current_vietnam_date",lambda:tomorrow)
    monkeypatch.setattr(web,"get_current_vietnam_date",lambda:tomorrow)
    assert admin.get("/api/details").json()["items"][0]["alert_level"]=="expired"
    assert admin.get("/api/overview").json()["summary"]["alert_counts"]["expired"]==1

def test_external_file_cache_and_fallback(admin,setup):
    assert admin.get("/api/overview").json()["summary"]["total_lots"]==1
    new=setup/"new.xlsx"
    new.write_bytes(book([row(),row(upc="002")]))
    old=(setup/"report.xlsx").stat().st_mtime_ns
    os.utime(new,ns=(old+1_000_000,old+1_000_000))
    assert admin.get("/api/overview").json()["summary"]["total_lots"]==2
    bad=setup/"bad.xlsx"; bad.write_bytes(b"broken")
    os.utime(bad,ns=(old+2_000_000,old+2_000_000))
    r=admin.get("/api/overview").json()
    assert r["summary"]["total_lots"]==2 and r["file_info"]["warning"]
    assert admin.get("/api/details").json()["count"]==2
    assert not admin.post("/api/data/refresh",headers=ORIGIN).json()["success"]

def test_config_atomic_and_env_isolation(setup,monkeypatch):
    monkeypatch.setenv("NETSUITE_PASSWORD","test-env-secret")
    cfg.save_settings({"thresholds":{"red_months":2}})
    raw=json.loads(cfg.SETTINGS_FILE.read_text(encoding="utf-8"))
    assert raw["netsuite"]["password"]!="test-env-secret"
    assert cfg.load_settings()["netsuite"]["password"]=="test-env-secret"
    monkeypatch.delenv("NETSUITE_PASSWORD")
    assert cfg.load_settings()["netsuite"]["password"]!="test-env-secret"
    before=cfg.SETTINGS_FILE.read_bytes()
    with patch.object(cfg.os,"replace",side_effect=OSError("synthetic failure")):
        with pytest.raises(Exception):
            cfg.save_settings({"thresholds":{"red_months":1}})
    assert cfg.SETTINGS_FILE.read_bytes()==before
    with pytest.raises(Exception):
        cfg.save_settings({"thresholds":{"red_months":10}})
    assert cfg.SETTINGS_FILE.read_bytes()==before

def test_scraper_staging_and_lock(setup,monkeypatch):
    from services import scraper_service as scraper
    class Fake:
        def __init__(self,**kw): self.directory=Path(kw["download_dir"])
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def login(self): return True
        def download_inventory(self):
            p=self.directory/"report.xlsx"; p.write_bytes(book([row(),row(upc="002")])); return p
    monkeypatch.setattr(scraper,"NetSuiteScraperService",Fake)
    cfg_={"netsuite":{"email":"fake@example.invalid","password":"fake","url":"https://example.invalid"}}
    assert scraper.run_scraper_task(cfg_)[0]
    assert len(ds.DataService.load_data())==2
    original=(setup/"report.xlsx").read_bytes()
    def corrupt(self):
        p=self.directory/"report.xlsx"; p.write_bytes(b"broken"); return p
    monkeypatch.setattr(Fake,"download_inventory",corrupt)
    assert not scraper.run_scraper_task(cfg_)[0]
    assert (setup/"report.xlsx").read_bytes()==original
    assert scraper._scraper_execution_lock.acquire(False)
    try: assert not scraper.run_scraper_task(cfg_)[0]
    finally: scraper._scraper_execution_lock.release()

def test_webhook_false_positive(monkeypatch):
    from services.email_service import EmailService
    from core.exceptions import EmailDeliveryError
    class Response:
        status_code=200
        def json(self): raise ValueError("not JSON")
    monkeypatch.setattr("requests.post",lambda *a,**k:Response())
    with pytest.raises(EmailDeliveryError):
        EmailService(google_sheets_webhook_url="https://example.invalid").send_email(["test@example.invalid"],"test","test")

def test_template_traversal_blocked(client):
    assert client.get("/templates/../app.py").status_code in (400,404)
    assert client.get("/templates/index.html").status_code==404

def test_masked_secrets_preserved(setup):
    initial=copy.deepcopy(cfg.DEFAULT_SETTINGS)
    initial["admin_password"]="test-admin-password"
    initial["netsuite"]["password"]="fake-ns-password"
    initial["email"]["gmail_api"]={"client_id":"fake","client_secret":"fake-secret","refresh_token":"fake-token"}
    cfg.SETTINGS_FILE.write_text(json.dumps(initial),encoding="utf-8")
    masked=cfg.get_masked_settings()
    assert masked["netsuite"]["password"]=="******"
    assert masked["email"]["gmail_api"]["client_secret"]=="******"
    assert masked["email"]["gmail_api"]["refresh_token"]=="******"
    cfg.save_settings(masked)
    assert cfg.load_settings()["netsuite"]["password"]=="fake-ns-password"
    assert cfg.load_settings()["email"]["gmail_api"]["refresh_token"]=="fake-token"

def test_threshold_boundary_and_invalid_dates(setup):
    path=setup/"boundary.xlsx"
    path.write_bytes(book([row(92),row(91),row(1),row(0)]))
    data=ds.DataService.load_data(path)
    assert list(data["alert_level"])==["orange","red","red","expired"]
    bad=setup/"dates.xlsx"
    bad.write_bytes(book([{**row(),C.EXPIRATION_DATE:"not a date"}]))
    from core.exceptions import DataProcessingError
    with pytest.raises(DataProcessingError): ds.DataService.load_data(bad)

def test_export_literal_formula_text(setup):
    from openpyxl import load_workbook
    path=setup/"formula.xlsx"
    # Write literal formula-like product text, not a workbook formula.
    with pd.ExcelWriter(path,engine="xlsxwriter",engine_kwargs={"options":{"strings_to_formulas":False}}) as writer:
        pd.DataFrame([{**row(),C.ITEM_NAME:"=1+1"}]).to_excel(writer,index=False)
    result=ds.DataService.export_to_excel_buffer(ds.DataService.load_data(path))
    ws=load_workbook(result).active
    assert ws["B5"].value=="=1+1" and ws["B5"].data_type=="s"

def test_config_fallback(setup):
    cfg.save_settings({"thresholds":{"red_months":2}})
    cfg.SETTINGS_FILE.write_text("broken",encoding="utf-8")
    assert cfg.load_settings()["thresholds"]["red_months"]==2

def test_viewer_local_env_fallback(client,setup,monkeypatch):
    (setup/".env").write_text("VIEWER_PASSWORD=test-local-viewer\n",encoding="utf-8")
    assert client.post("/api/auth/login",json={"password":"test-local-viewer"},headers=ORIGIN).json()["role"]=="viewer"
    assert client.get("/api/settings").status_code==403
    monkeypatch.setenv("VIEWER_PASSWORD","test-host-viewer")
    assert client.get("/api/details").status_code==401
    assert client.post("/api/auth/login",json={"password":"test-host-viewer"},headers=ORIGIN).json()["role"]=="viewer"

def test_cookie_allows_top_level_links_without_weakening_csrf(client):
    response=client.post("/api/auth/login",json={"password":"test-admin-password"},headers=ORIGIN)
    assert response.status_code==200
    cookie=response.headers["set-cookie"].lower()
    assert "samesite=lax" in cookie and "httponly" in cookie and "max-age=2592000" in cookie
    assert client.get("/",headers={"Sec-Fetch-Site":"cross-site","Sec-Fetch-Mode":"navigate"}).status_code==200
    # Lax only enables safe navigation, not cross-site state changes.
    response=client.post("/api/data/refresh",headers={"Origin":"http://192.168.3.64:9000","Sec-Fetch-Site":"cross-site"})
    assert response.status_code==403
    assert client.get("/api/auth/status").json()["role"]=="admin"

def test_persistent_30_day_session_and_logout(client,setup,monkeypatch):
    import importlib, hashlib, time, sqlite3
    response=client.post("/api/auth/login",json={"password":"test-admin-password"},headers=ORIGIN)
    assert response.status_code==200
    token=response.json()["token"]
    assert "max-age=2592000" in response.headers["set-cookie"].lower()
    with auth._db() as db:
        row=db.execute("SELECT token_hash,expires_at,credential_tag FROM sessions").fetchone()
        assert row[0]==hashlib.sha256(token.encode()).hexdigest() and row[0]!=token
        assert 2591990 < row[1]-time.time() <= 2592000
        assert len(row[2])==32
    # Module reload discards process memory, while session remains in private SQLite.
    importlib.reload(auth)
    assert client.get("/api/auth/status").json()["role"]=="admin"
    assert client.post("/auth/logout",headers={"Origin":"https://other.invalid"},follow_redirects=False).status_code==403
    assert client.get("/api/auth/status").json()["role"]=="admin"
    r=client.post("/auth/logout",headers=ORIGIN,follow_redirects=False)
    assert r.status_code==303 and r.headers["location"]=="/login" and "max-age=0" in r.headers["set-cookie"].lower()
    importlib.reload(auth)
    # Even replay of the old token fails after restart.
    assert client.get("/api/auth/status",headers={"Authorization":"Bearer "+token}).status_code==401
    assert not client.get("/",follow_redirects=False).status_code==200

def test_content_hash_assets_and_native_logout_form(admin):
    import re,hashlib
    html=admin.get("/").text
    assert 'action="/auth/logout" method="post"' in html
    url=re.search(r'src="(/assets/[0-9a-f]{20}/app\.js)"',html).group(1)
    res=admin.get(url)
    assert res.status_code==200
    assert hashlib.sha256(res.content).hexdigest()[:20] in url
    assert "immutable" in res.headers["cache-control"]
    assert admin.get("/app.js").headers["cache-control"]=="no-store"
    assert admin.get("/assets/invalid/app.js").status_code==404
    assert admin.post("/auth/logout",headers=ORIGIN,follow_redirects=False).status_code==303
    login=admin.get("/login").text
    for url in re.findall(r'(?:src|href)="(/assets/[0-9a-f]{20}/login\.(?:js|css))"',login):
        assert admin.get(url).status_code==200
    assert "/assets/" in login

def test_viewer_session_rotation_and_expired_logout(client,monkeypatch):
    monkeypatch.setenv("VIEWER_PASSWORD","viewer-password-before")
    r=client.post("/api/auth/login",json={"password":"viewer-password-before"},headers=ORIGIN)
    old=r.json()["token"]
    assert r.json()["role"]=="viewer"
    monkeypatch.setenv("VIEWER_PASSWORD","viewer-password-after")
    assert client.get("/api/auth/status").status_code==401
    # Logout remains idempotent even with an invalid/expired session.
    assert client.post("/auth/logout",headers=ORIGIN,follow_redirects=False).status_code==303
    assert client.get("/api/auth/status",headers={"Authorization":"Bearer "+old}).status_code==401
