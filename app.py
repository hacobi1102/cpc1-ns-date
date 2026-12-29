"""
app.py - CPC1 Dashboard: FastAPI Backend Server.
Phục vụ API dữ liệu tồn kho, cài đặt, scraper, email và file tĩnh.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import os
import tempfile
import threading
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, Header, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from core.config import (
    BASE_DIR,
    DATA_DIR,
    DEFAULT_SETTINGS,
    ensure_data_dir,
    load_settings,
    save_settings,
    get_masked_settings,
    get_latest_data_file,
    iter_data_files,
)
from core.constants import ALERT_COLORS, AlertLevel, DEFAULT_THRESHOLDS, InventoryColumns
from core.logger import setup_logger
from services.data_service import DataService, get_current_vietnam_date, apply_expiration_status, MAX_FILE_BYTES
from services.inventory_store import publish_inventory
from core.exceptions import ConfigError, DataProcessingError, DataFileNotFoundError
from core import auth, sso
from services.scheduler_service import get_scheduler_service, get_scheduler_execution_log

logger = setup_logger("App")
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

class RedactSSOCallback(logging.Filter):
    def filter(self, record):
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str) and args[2].startswith("/auth/sso/callback?"):
            record.args = (*args[:2], "/auth/sso/callback", *args[3:])
        return True

logging.getLogger("uvicorn.access").addFilter(RedactSSOCallback())


# ─── Concurrency lock cho Scraper (chống mở nhiều Chrome gây OOM RAM) ────────
_scraper_lock = asyncio.Lock()

# Concurrency for consistent snapshots, including concurrent API requests.
_data_lock = threading.RLock()

# ─── Quản lý dữ liệu runtime + cache thông minh ─────────────────────────────
_runtime: Dict[str, Any] = {
    "current_file": "N/A",
    "file_time": "N/A",
    "last_refresh": "N/A",
}

# Cache DataFrame + settings trong RAM — invalidate khi file thay đổi
_df_cache: Dict[str, Any] = {"df": None, "settings": None, "mtime": 0.0, "path": ""}
# Cache kết quả overview — invalidate cùng _df_cache
_overview_cache: Dict[str, Any] = {"data": None, "mtime": 0.0}


def _invalidate_caches() -> None:
    with _data_lock:
        _df_cache["key"] = None
        _overview_cache["data"] = None


def _refresh_data() -> Optional[Any]:
    """One coherent snapshot; always check source files, thresholds and Vietnam date."""
    with _data_lock:
        settings = load_settings()
        thresholds = settings.get("thresholds", DEFAULT_THRESHOLDS)
        today = str(get_current_vietnam_date())
        candidates = []
        for path in iter_data_files():
            try:
                st = path.stat()
                candidates.append((str(path), st.st_mtime_ns, st.st_size))
            except OSError:
                continue
        key = (tuple(candidates), tuple(sorted(thresholds.items())), today)
        if _df_cache.get("key") == key:
            _df_cache["settings"] = settings
            return _df_cache["df"]
        warning = ""
        try:
            path, df, skipped = DataService.load_latest_valid(thresholds)
            mtime = path.stat().st_mtime
            if skipped:
                warning = f"Đã bỏ qua {skipped} file mới không hợp lệ; đang dùng báo cáo hợp lệ gần nhất."
            _runtime.update(current_file=path.name, file_time=datetime.fromtimestamp(mtime,tz=VN_TZ).strftime("%d/%m/%Y %H:%M:%S"))
            _df_cache.update(path=str(path),mtime=mtime)
        except (DataFileNotFoundError, DataProcessingError, OSError):
            old = _df_cache.get("df")
            df = apply_expiration_status(old,today,thresholds) if old is not None else None
            warning = "Không tìm thấy file mới hợp lệ; đang dùng bản dữ liệu tốt gần nhất." if df is not None else "Không có báo cáo tồn kho hợp lệ."
            if df is None:
                _runtime.update(current_file="N/A",file_time="N/A")
        _runtime["warning"] = warning
        _runtime["last_refresh"] = datetime.now(VN_TZ).strftime("%d/%m/%Y %H:%M:%S")
        _df_cache.update(df=df,settings=settings,key=key)
        _overview_cache["data"] = None
        return df


# ─── FastAPI Lifespan (Scheduler) ────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Khởi động APScheduler khi server bật, dừng khi server tắt."""
    scheduler = get_scheduler_service()
    settings = load_settings()
    scheduler.start()
    scheduler.update_schedules(settings)
    _refresh_data()
    logger.info("CPC1 Dashboard đã khởi động thành công.")
    yield
    scheduler.shutdown()
    logger.info("CPC1 Dashboard đã dừng.")


app = FastAPI(title="CPC1 - Cảnh báo Hạn dùng", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

_ADMIN_PATHS = {"/api/data/upload", "/api/data/refresh", "/api/settings", "/api/settings/reset",
                "/api/scraper/fetch", "/api/scraper/test", "/api/email/test", "/api/scheduler/log"}

@app.middleware("http")
async def protect_dashboard(request: Request, call_next):
    path = request.url.path.rstrip("/") or "/"
    local_role = auth.role_from(request)
    request.state.local_role = local_role
    role = local_role
    sso_error = False
    # Local login/unlock/logout must remain usable even if a stale SSO cookie
    # is present and the identity portal cannot be reached.
    auth_paths = {"/api/auth/login", "/api/auth/unlock", "/api/auth/lock", "/auth/logout"}
    protected = path in ("/", "/login") or path.startswith("/api/")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin_ok = sso.csrf_ok(request) if sso.enabled() and sso.origin_for(request) else auth.same_origin(request)
        if not origin_ok:
            return JSONResponse({"detail":"Yêu cầu không cùng nguồn."},status_code=403)
    if not role and protected and path not in auth_paths:
        try:
            role = await asyncio.to_thread(sso.role_from, request)
        except sso.SSOVerificationUnavailable:
            sso_error = True
            if path != "/login":
                return JSONResponse({"detail":"KDCPC1 ID tạm thời chưa phản hồi. Vui lòng thử lại hoặc đăng nhập nội bộ."},
                                    status_code=503, headers={"Cache-Control":"no-store","Retry-After":"3"})
    request.state.role = role
    request.state.sso_unavailable = sso_error
    if path == "/" and not role:
        return RedirectResponse("/login", status_code=303,headers={"Cache-Control":"no-store"})
    if path.startswith("/api/") and path not in ("/api/auth/login","/api/auth/unlock","/api/auth/lock"):
        if not role:
            return JSONResponse({"detail":"Vui lòng đăng nhập."}, status_code=401)
        if path in _ADMIN_PATHS and role != "admin":
            return JSONResponse({"detail":"Chỉ quản trị viên được thực hiện."},status_code=403)
    response = await call_next(request)
    if path in ("/","/login","/auth/logout") or path.startswith(("/api/","/auth/sso/")):
        response.headers["Cache-Control"]="no-store"
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["X-Frame-Options"]="DENY"
    response.headers["Referrer-Policy"]="no-referrer" if path.startswith("/auth/sso/") else "same-origin"
    return response


# Mount static & template files
STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

TEMPLATES_DIR = BASE_DIR / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

_ASSET_TYPES = {"app.js":"application/javascript","login.js":"application/javascript","login.css":"text/css"}

def _asset_urls():
    return {name.replace(".","_"):f"/assets/{hashlib.sha256((STATIC_DIR/name).read_bytes()).hexdigest()[:20]}/{name}" for name in _ASSET_TYPES}

@app.get("/assets/{version}/{filename}")
async def versioned_asset(version: str, filename: str):
    # A distinct path, not just a query string, defeats CDN rules ignoring queries.
    if filename not in _ASSET_TYPES:
        raise HTTPException(404,"File not found")
    content = (STATIC_DIR/filename).read_bytes()
    if version != hashlib.sha256(content).hexdigest()[:20]:
        raise HTTPException(404,"Asset version not found")
    return Response(content,media_type=_ASSET_TYPES[filename],headers={"Cache-Control":"public,max-age=31536000,immutable"})



# ─── Root: Serve index.html via Jinja2 ────────────────────────────────────────
@app.get("/")
async def root(request: Request):
    index_template = TEMPLATES_DIR / "index.html"
    if index_template.exists():
        return templates.TemplateResponse(request=request, name="index.html", context={"assets":_asset_urls()})
    return JSONResponse({"error": "Frontend chưa được build. Không tìm thấy templates/index.html."}, status_code=404)


@app.get("/login")
async def login_page(request: Request):
    if request.state.role:
        return RedirectResponse("/",status_code=303)
    errors = {
        "sso_config": "KDCPC1 ID chưa được cấu hình đầy đủ trên địa chỉ này.",
        "sso_invalid": "Phiên SSO không hợp lệ, hết hạn hoặc chưa được cấp quyền ứng dụng.",
        "sso_unavailable": "KDCPC1 ID tạm thời chưa phản hồi. Vui lòng thử lại hoặc dùng mật khẩu nội bộ.",
    }
    error = errors.get(request.query_params.get("error", ""))
    return templates.TemplateResponse(request=request, name="login.html",
        context={"assets":_asset_urls(), "sso_enabled":bool(sso.client() and sso.origin_for(request)),
                 "force_local":request.query_params.get("local") == "1",
                 "sso_unavailable":getattr(request.state,"sso_unavailable",False),
                 "sso_error":error})

@app.get("/auth/sso/login")
def sso_login(request: Request, switch: int = 0):
    return sso.login_start(request, switch == 1)

@app.get("/auth/sso/callback")
def sso_callback(request: Request):
    return sso.callback(request)


# ─── Serve static assets từ root path (relative refs trong index.html) ────────
@app.get("/app.js")
async def serve_app_js():
    return FileResponse(str(STATIC_DIR / "app.js"), media_type="application/javascript",headers={"Cache-Control":"no-store"})


# ─── Favicon & Root SEO Icons ────────────────────────────────────────────────
@app.get("/favicon.ico")
async def favicon():
    icon = BASE_DIR / "templates" / "favicon.ico"
    if icon.exists():
        return FileResponse(str(icon))
    return JSONResponse({}, status_code=204)


@app.get("/apple-touch-icon.png")
@app.get("/apple-touch-icon-precomposed.png")
async def apple_touch_icon():
    icon = BASE_DIR / "templates" / "apple-touch-icon.png"
    if icon.exists():
        return FileResponse(str(icon))
    return JSONResponse({}, status_code=204)


@app.get("/site.webmanifest")
async def site_manifest():
    manifest = BASE_DIR / "templates" / "site.webmanifest"
    if manifest.exists():
        return FileResponse(str(manifest), media_type="application/manifest+json")
    return JSONResponse({}, status_code=404)


# ─── Serve template assets (logo, icons) ─────────────────────────────────────
@app.get("/templates/{filename}")
async def serve_template_asset(filename: str):
    templates_dir = (BASE_DIR / "templates").resolve()
    file_path = (templates_dir / filename).resolve()
    if file_path.is_relative_to(templates_dir) and file_path.exists() and file_path.is_file() and file_path.suffix.lower() in (".png",".ico",".webmanifest"):
        return FileResponse(str(file_path))
    raise HTTPException(status_code=404, detail="File not found")


# ─── Data Management: Refresh & Upload ───────────────────────────────────────
@app.post("/api/data/refresh")
async def api_refresh_data():
    _invalidate_caches()
    df = await asyncio.to_thread(_refresh_data)
    with _data_lock:
        info = dict(_runtime)
    success = df is not None and not info.get("warning")
    return {"success": success, "message": info.get("warning") or "Đã làm mới dữ liệu tồn kho thành công!", "file_info": info}


@app.post("/api/data/upload")
async def api_upload_data(file: UploadFile = File(...), last_modified: Optional[int] = Form(None)):
    if not file.filename or Path(file.filename).suffix.lower() not in (".xlsx", ".xls"):
        raise HTTPException(400, "Chỉ hỗ trợ file Excel (.xlsx, .xls).")
    # No live inventory file is touched before validation succeeds.
    try:
        with tempfile.TemporaryDirectory(prefix="cpc1-upload-") as tmp:
            staged = Path(tmp) / ("report" + Path(file.filename).suffix.lower())
            total = 0
            with staged.open("wb") as out:
                while chunk := await file.read(1024 * 1024):
                    total += len(chunk)
                    if total > MAX_FILE_BYTES:
                        raise HTTPException(400, "Dung lượng file vượt quá 25 MB.")
                    out.write(chunk)
            if not total:
                raise HTTPException(400,"File tải lên rỗng (0 bytes).")
            path, rows = await asyncio.to_thread(publish_inventory, staged, file.filename)
        await asyncio.to_thread(_refresh_data)
        return {"success":True,"message":f"Đã tải lên và nạp thành công {rows:,} dòng!", "file_info":dict(_runtime),"rows_count":rows}
    except DataProcessingError as e:
        raise HTTPException(400,str(e)) from e
    except OSError as e:
        logger.warning("Không thể lưu báo cáo Excel.",exc_info=True)
        raise HTTPException(500,"Không thể lưu báo cáo.") from e
    finally:
        await file.close()


# ═══════════════════════════════════════════════════════════════════════════════
#  API DATA ENDPOINTS
# ═══════════════════════════════════════════════════════════════════════════════

def _load_df():
    with _data_lock:
        df = _refresh_data()
        return df, _df_cache["settings"]


def _get_overview_sync() -> dict:
    """Hàm đồng bộ xử lý dữ liệu tổng quan (có cache RAM)."""
    with _data_lock:
        return _build_overview_locked()


def _build_overview_locked():
    df, settings = _load_df()
    if _overview_cache["data"] is not None:
        # Cập nhật next_sync (luôn thay đổi theo thời gian thực)
        cached = _overview_cache["data"]
        scheduler = get_scheduler_service()
        cached["file_info"]["next_sync"] = scheduler.get_next_run_time("data_fetch")
        return cached

    if df is None:
        return {"has_data": False, "file_info": dict(_runtime)}

    thresholds = settings.get("thresholds", DEFAULT_THRESHOLDS)
    summary = DataService.get_summary(df)

    # KPI data
    alert_counts = summary.get("alert_counts", {})

    # Pie chart data
    pie_data = []
    for level in [AlertLevel.EXPIRED, AlertLevel.RED, AlertLevel.ORANGE, AlertLevel.YELLOW, AlertLevel.GREEN]:
        k = level.value
        cfg = ALERT_COLORS[k]
        pie_data.append({
            "label": cfg["label"],
            "value": alert_counts.get(k, 0),
            "color": cfg["hex"],
        })

    # Top 10 bar chart data
    top10 = summary.get("top_10_soonest", None)
    top10_data = []
    if top10 is not None and not top10.empty:
        for _, row in top10[top10[InventoryColumns.DAYS_REMAINING].notna()].iterrows():
            alert_k = str(row.get(InventoryColumns.ALERT_LEVEL, "green"))
            alert_cfg = ALERT_COLORS.get(alert_k, ALERT_COLORS["green"])
            top10_data.append({
                "name": str(row.get(InventoryColumns.ITEM_NAME, "")).strip(),
                "exp_date": str(row.get(InventoryColumns.EXPIRATION_DATE_STR, "")),
                "days": int(row.get(InventoryColumns.DAYS_REMAINING, 0)) if pd.notna(row.get(InventoryColumns.DAYS_REMAINING)) else 0,
                "months": round(float(row.get(InventoryColumns.MONTHS_REMAINING, 0)), 1) if pd.notna(row.get(InventoryColumns.MONTHS_REMAINING)) else 0.0,
                "on_hand": int(row.get(InventoryColumns.ON_HAND, 0)) if pd.notna(row.get(InventoryColumns.ON_HAND)) else 0,
                "color": alert_cfg["hex"],
                "alert_level": alert_k,
                "alert_label": alert_cfg["label"],
                "alert_bg": alert_cfg["bg"],
                "alert_text": alert_cfg["text"],
            })

    # Scheduler next run
    scheduler = get_scheduler_service()
    next_sync = scheduler.get_next_run_time("data_fetch")

    result = {
        "has_data": True,
        "summary": {
            "total_items": summary.get("total_items", 0),
            "total_lots": summary.get("total_lots", len(df)),
            "total_on_hand": summary.get("total_on_hand", 0),
            "total_available": summary.get("total_available", 0),
            "alert_counts": alert_counts,
        },
        "thresholds": thresholds,
        "charts": {
            "pie": pie_data,
            "top10": top10_data,
        },
        "file_info": {
            "current_file": _runtime["current_file"],
            "file_time": _runtime["file_time"],
            "last_refresh": _runtime["last_refresh"],
            "next_sync": next_sync,
            "warning": _runtime.get("warning",""),
        },
    }

    # Lưu cache overview
    _overview_cache.update(data=result, mtime=_df_cache["mtime"])
    return result


@app.get("/api/overview")
async def api_overview():
    """Trả về dữ liệu tổng quan: KPI, biểu đồ, thông tin file (non-blocking threadpool)."""
    return await asyncio.to_thread(_get_overview_sync)


def _df_to_records(df: Optional[pd.DataFrame]) -> list:
    """Chuyển đổi DataFrame thành danh sách dict cho JSON response (tối ưu)."""
    if df is None or df.empty:
        return []

    cols = [
        InventoryColumns.ALERT_LEVEL,
        InventoryColumns.ITEM_NAME,
        InventoryColumns.UPC_CODE,
        InventoryColumns.EXPIRATION_DATE_STR,
        InventoryColumns.DAYS_REMAINING,
        InventoryColumns.MONTHS_REMAINING,
        InventoryColumns.ON_HAND,
        InventoryColumns.AVAILABLE,
        InventoryColumns.STATUS,
        InventoryColumns.SUPPLIER_LOT_NUMBER,
        InventoryColumns.LOCATION,
        InventoryColumns.BUSINESS_CENTER,
    ]
    available_cols = [c for c in cols if c in df.columns]
    subset = df[available_cols]  # View — không copy, chỉ đọc

    # Pre-build alert lookup dicts (tránh gọi lambda từng dòng)
    _label_map = {k: v.get("label", k) for k, v in ALERT_COLORS.items()}
    _label_map["no_date"] = ALERT_COLORS["no_date"]["label"]
    _bg_map = {k: v.get("bg", "#94a3b8") for k, v in ALERT_COLORS.items()}
    _bg_map["no_date"] = "#94a3b8"
    _text_map = {k: v.get("text", "#ffffff") for k, v in ALERT_COLORS.items()}
    _text_map["no_date"] = "#ffffff"

    # Map alert fields bằng vectorized .map() trực tiếp
    if InventoryColumns.ALERT_LEVEL in subset.columns:
        alert_s = subset[InventoryColumns.ALERT_LEVEL].fillna("no_date").astype(str)
        result_df = subset.assign(
            alert_label=alert_s.map(_label_map).fillna(alert_s),
            alert_bg=alert_s.map(_bg_map).fillna("#94a3b8"),
            alert_text=alert_s.map(_text_map).fillna("#ffffff"),
        )
    else:
        result_df = subset

    # Chuyển NaN → None cho JSON serialization chuẩn
    return result_df.astype(object).where(pd.notna(result_df), None).to_dict(orient="records")


def _get_short_expiry_sync(search: str = "") -> dict:
    """Hàm đồng bộ lọc thuốc hạn dùng ngắn."""
    df, settings = _load_df()
    if df is None:
        return {"has_data": False, "count": 0, "stats": {}, "items": []}

    thresholds = settings.get("thresholds", DEFAULT_THRESHOLDS)
    yellow_limit = thresholds.get("yellow_months", 12)

    if InventoryColumns.MONTHS_REMAINING in df.columns:
        short_df = df[df[InventoryColumns.DAYS_REMAINING] / 30.44 <= yellow_limit].sort_values(
            InventoryColumns.DAYS_REMAINING, ascending=True
        ).copy()
    else:
        short_df = df.copy()

    # Search filter tối ưu dùng pre-computed index
    if search.strip():
        kw = search.strip().lower()
        if "_search_index" in short_df.columns:
            short_df = short_df[short_df["_search_index"].str.contains(kw, na=False, regex=False)]
        else:
            mask = pd.Series(False, index=short_df.index)
            for col in [InventoryColumns.ITEM_NAME, InventoryColumns.UPC_CODE, InventoryColumns.SUPPLIER_LOT_NUMBER]:
                if col in short_df.columns:
                    mask |= short_df[col].astype(str).str.lower().str.contains(kw, na=False, regex=False)
            short_df = short_df[mask]

    # Stats
    stats = {}
    for level in [AlertLevel.EXPIRED, AlertLevel.RED, AlertLevel.ORANGE, AlertLevel.YELLOW]:
        if InventoryColumns.ALERT_LEVEL in short_df.columns:
            stats[level.value] = int(len(short_df[short_df[InventoryColumns.ALERT_LEVEL] == level.value]))
        else:
            stats[level.value] = 0

    return {
        "has_data": True,
        "count": len(short_df),
        "yellow_limit": yellow_limit,
        "thresholds": thresholds,
        "stats": stats,
        "items": _df_to_records(short_df),
    }


@app.get("/api/short-expiry")
async def api_short_expiry(search: str = Query("", alias="search")):
    """Trả về danh sách thuốc hạn dùng ngắn (≤ yellow_months, non-blocking threadpool)."""
    return await asyncio.to_thread(_get_short_expiry_sync, search)


def _get_details_sync(bc: str, loc: str, status: str, alert: str, search: str) -> dict:
    """Hàm đồng bộ lọc dữ liệu tồn kho theo đa tiêu chí."""
    df, settings = _load_df()
    if df is None:
        return {"has_data": False, "count": 0, "items": []}

    filtered = DataService.filter_data(
        df,
        business_center=bc if bc else None,
        location=loc if loc else None,
        status=status if status else None,
        alert_level=alert if alert else None,
        search_text=search if search else None,
    )

    return {
        "has_data": True,
        "count": len(filtered),
        "items": _df_to_records(filtered),
    }


@app.get("/api/details")
async def api_details(
    bc: str = Query("", alias="bc"),
    loc: str = Query("", alias="loc"),
    status: str = Query("", alias="status"),
    alert: str = Query("", alias="alert"),
    search: str = Query("", alias="search"),
):
    """Trả về danh sách tồn kho đã lọc theo bộ lọc đa tiêu chí (non-blocking threadpool)."""
    return await asyncio.to_thread(_get_details_sync, bc, loc, status, alert, search)


def _get_filters_sync() -> dict:
    """Hàm đồng bộ trích xuất danh sách giá trị bộ lọc."""
    df, _ = _load_df()
    if df is None:
        return {"business_centers": [], "locations": [], "statuses": [], "alert_levels": []}

    def _unique_sorted(col_name):
        if col_name in df.columns:
            return sorted([str(x) for x in df[col_name].dropna().unique() if str(x).strip()])
        return []

    alert_levels = [
        {"key": k, "label": ALERT_COLORS[k]["label"]}
        for k in [AlertLevel.EXPIRED.value, AlertLevel.RED.value, AlertLevel.ORANGE.value, AlertLevel.YELLOW.value, AlertLevel.GREEN.value]
    ]

    return {
        "business_centers": _unique_sorted(InventoryColumns.BUSINESS_CENTER),
        "locations": _unique_sorted(InventoryColumns.LOCATION),
        "statuses": _unique_sorted(InventoryColumns.STATUS),
        "alert_levels": alert_levels,
    }


@app.get("/api/filters")
async def api_filters():
    """Trả về danh sách giá trị cho các dropdown bộ lọc (non-blocking threadpool)."""
    return await asyncio.to_thread(_get_filters_sync)


def _generate_export_sync(type: str, bc: str, loc: str, status: str, alert: str, search: str):
    """Hàm đồng bộ xuất dữ liệu ra file Excel buffer."""
    df, settings = _load_df()
    if df is None:
        raise HTTPException(status_code=404, detail="Không có dữ liệu.")

    thresholds = settings.get("thresholds", DEFAULT_THRESHOLDS)

    if type == "short":
        yellow_limit = thresholds.get("yellow_months", 12)
        if InventoryColumns.MONTHS_REMAINING in df.columns:
            export_df = df[df[InventoryColumns.DAYS_REMAINING] / 30.44 <= yellow_limit].sort_values(
                InventoryColumns.DAYS_REMAINING, ascending=True
            ).copy()
        else:
            export_df = df.copy()
        title = f"DANH SÁCH THUỐC HẠN DÙNG NGẮN (≤ {yellow_limit} THÁNG)"
        filename = f"han_dung_ngan_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    else:
        export_df = DataService.filter_data(
            df,
            business_center=bc if bc else None,
            location=loc if loc else None,
            status=status if status else None,
            alert_level=alert if alert else None,
            search_text=search if search else None,
        )
        title = "CPC1 - BÁO CÁO CHI TIẾT TỒN KHO & HẠN DÙNG THUỐC"
        filename = f"canh_bao_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"

    buffer = DataService.export_to_excel_buffer(export_df, report_title=title)
    return buffer.getvalue(), filename


@app.get("/api/export")
async def api_export(
    type: str = Query("all", alias="type"),
    bc: str = Query(""),
    loc: str = Query(""),
    status: str = Query(""),
    alert: str = Query(""),
    search: str = Query(""),
):
    """Xuất file Excel cho kết quả lọc hoặc hạn dùng ngắn (non-blocking threadpool)."""
    raw_bytes, filename = await asyncio.to_thread(_generate_export_sync, type, bc, loc, status, alert, search)

    return StreamingResponse(
        io.BytesIO(raw_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# ═══════════════════════════════════════════════════════════════════════════════
#  API AUTH & SETTINGS
# ═══════════════════════════════════════════════════════════════════════════════

class UnlockRequest(BaseModel):
    password: str


def _login_response(req: UnlockRequest, request: Request, admin_only=False):
    try:
        role, token, limited = auth.authenticate(request,req.password,admin_only=admin_only)
    except (auth.SessionStoreError,OSError):
        return JSONResponse({"success":False,"message":"Không thể lưu phiên đăng nhập. Vui lòng liên hệ quản trị viên."},status_code=503)
    if limited:
        return JSONResponse({"success":False,"message":"Thử quá nhiều lần. Vui lòng chờ 5 phút."},status_code=429,headers={"Retry-After":"300"})
    if not token:
        return JSONResponse({"success":False,"message":"Mật khẩu không chính xác hoặc chưa được cấu hình."},status_code=401)
    response = JSONResponse({"success":True,"role":role,"token":token})
    auth.set_cookie(response,request,token)
    return response


@app.post("/api/auth/login")
async def api_login(req: UnlockRequest, request: Request):
    return _login_response(req,request)


@app.post("/api/auth/unlock")
async def api_auth_unlock(req: UnlockRequest, request: Request):
    return _login_response(req,request,admin_only=True)


@app.get("/api/auth/status")
async def api_auth_status(request: Request):
    return {"role":request.state.role}


@app.post("/api/auth/lock")
async def api_auth_lock(request: Request):
    try:
        auth.revoke(request)
    except auth.SessionStoreError:
        return JSONResponse({"success":False,"message":"Không thể hủy phiên. Vui lòng thử lại."},status_code=503)
    response = sso.logout_response(request, as_json=True)
    auth.clear_cookie(response,request)
    return response


@app.post("/auth/logout")
async def logout_page(request: Request):
    # Standard HTML form, works even when a CDN serves stale JavaScript.
    try:
        auth.revoke(request)
    except auth.SessionStoreError:
        return JSONResponse({"detail":"Không thể hủy phiên. Vui lòng thử lại."},status_code=503)
    response = sso.logout_response(request)
    auth.clear_cookie(response,request)
    return response


@app.get("/api/settings")
async def api_get_settings():
    """Lấy cấu hình hiện tại đã che giấu mật khẩu (yêu cầu xác thực)."""
    settings = get_masked_settings()
    return {"success": True, "settings": settings}


@app.post("/api/settings")
async def api_save_settings(request: Request):
    """Lưu cấu hình mới, bảo toàn secrets khi bị mask (yêu cầu xác thực)."""
    body = await request.json()
    previous_admin = load_settings().get("admin_password","")
    try:
        await asyncio.to_thread(save_settings, body)
    except ConfigError as e:
        raise HTTPException(400,str(e)) from e

    if load_settings().get("admin_password","") != previous_admin:
        try:
            auth.revoke_role("admin")
        except auth.SessionStoreError:
            logger.warning("Không thể dọn phiên cũ; kiểm tra mật khẩu vẫn được áp dụng.")

    # Cập nhật scheduler với cấu hình mới
    get_scheduler_service().update_schedules(load_settings())
    await asyncio.to_thread(_refresh_data)

    return {"success": True, "message": "Đã lưu cài đặt thành công!"}


@app.post("/api/settings/reset")
async def api_reset_settings():
    """Khôi phục cài đặt mặc định (yêu cầu xác thực)."""
    await asyncio.to_thread(save_settings, DEFAULT_SETTINGS)
    get_scheduler_service().update_schedules(load_settings())
    await asyncio.to_thread(_refresh_data)
    return {"success": True, "message": "Đã khôi phục cài đặt mặc định!"}


# ═══════════════════════════════════════════════════════════════════════════════
#  API SCRAPER & EMAIL
# ═══════════════════════════════════════════════════════════════════════════════
MASKED_SECRET = "******"


@app.post("/api/scraper/fetch")
async def api_scraper_fetch(request: Request):
    """Tải dữ liệu từ NetSuite (yêu cầu xác thực, có Mutex Lock chống mở nhiều Chrome gây OOM)."""
    if _scraper_lock.locked():
        return JSONResponse(
            status_code=409,
            content={"success": False, "message": "Tác vụ cào dữ liệu NetSuite đang thực thi. Vui lòng chờ hoàn tất!"}
        )

    async with _scraper_lock:
        from services.scraper_service import run_scraper_task
        body = await request.json()

        # Resolve mật khẩu masked: nếu frontend gửi "******" thì dùng mật khẩu thật từ settings
        if body and "netsuite" in body:
            ns = body["netsuite"]
            if ns.get("password") == MASKED_SECRET:
                real_settings = load_settings()
                ns["password"] = real_settings.get("netsuite", {}).get("password", "")

        success, message = await asyncio.to_thread(run_scraper_task, body if body else None)
        if success:
            await asyncio.to_thread(_refresh_data)
        return {"success": success, "message": message}


@app.post("/api/scraper/test")
async def api_scraper_test(request: Request):
    """Test đăng nhập NetSuite (yêu cầu xác thực, kiểm soát Concurrency Lock)."""
    if _scraper_lock.locked():
        return JSONResponse(
            status_code=409,
            content={"success": False, "message": "Trình duyệt đang bận xử lý tác vụ khác. Vui lòng chờ!"}
        )

    async with _scraper_lock:
        from services.scraper_service import NetSuiteScraperService, _scraper_execution_lock
        body = await request.json()

        # Resolve mật khẩu masked
        email = body.get("email", "")
        pwd = body.get("password", "")
        url = body.get("url", "")
        if pwd == MASKED_SECRET:
            real_settings = load_settings()
            pwd = real_settings.get("netsuite", {}).get("password", "")

        def _do_test_login(email: str, pwd: str, url: str) -> dict:
            if not _scraper_execution_lock.acquire(blocking=False):
                return {"success":False,"message":"Tác vụ NetSuite đang chạy."}
            try:
                with tempfile.TemporaryDirectory(prefix="cpc1-login-") as tmp, NetSuiteScraperService(
                    email=email,
                    password=pwd,
                    url=url,
                    download_dir=tmp,
                ) as scraper:
                    if scraper.login():
                        return {"success": True, "message": "Đăng nhập NetSuite thành công!"}
                    return {"success": False, "message": "Đăng nhập thất bại. Kiểm tra lại email/mật khẩu."}
            except Exception as e:
                return {"success": False, "message": "Không thể kiểm tra đăng nhập NetSuite."}
            finally:
                _scraper_execution_lock.release()

        return await asyncio.to_thread(
            _do_test_login,
            email,
            pwd,
            url,
        )


@app.post("/api/email/test")
async def api_email_test(request: Request):
    """Gửi email test (yêu cầu xác thực, chạy luồng riêng tránh treo event loop)."""
    from services.email_service import send_alert_notification
    body = await request.json()
    saved = load_settings().get("email",{}).get("gmail_api",{})
    gmail = body.get("email",{}).get("gmail_api",{})
    for key in ("client_secret","refresh_token"):
        if gmail.get(key) == MASKED_SECRET:
            gmail[key] = saved.get(key,"")
    success, message = await asyncio.to_thread(send_alert_notification, body)
    return {"success": success, "message": message}


@app.get("/api/scheduler/log")
async def api_scheduler_log():
    """Lấy lịch sử thực thi scheduler."""
    log = get_scheduler_execution_log()
    return {"log": log[-10:] if log else []}


# ═══════════════════════════════════════════════════════════════════════════════
#  ENTRY POINT
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8002, reload=os.getenv("CPC1_DEV_RELOAD") == "1")
