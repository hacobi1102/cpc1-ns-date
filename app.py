"""
app.py - CPC1 Dashboard: FastAPI Backend Server.
Phục vụ API dữ liệu tồn kho, cài đặt, scraper, email và file tĩnh.
"""

from __future__ import annotations

import asyncio
import io
import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, Header, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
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
)
from core.constants import ALERT_COLORS, AlertLevel, DEFAULT_THRESHOLDS, InventoryColumns
from core.logger import setup_logger
from services.data_service import DataService
from services.scheduler_service import get_scheduler_service, get_scheduler_execution_log

logger = setup_logger("App")
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

# ─── Concurrency lock cho Scraper (chống mở nhiều Chrome gây OOM RAM) ────────
_scraper_lock = asyncio.Lock()

# ─── Quản lý session tokens (auth đơn giản) ──────────────────────────────────
_active_tokens: set[str] = set()


def _verify_token(authorization: Optional[str] = Header(None)) -> None:
    """Kiểm tra token xác thực cho các endpoint bảo mật."""
    if not authorization:
        raise HTTPException(status_code=401, detail="Chưa xác thực. Vui lòng mở khóa cài đặt.")
    token = authorization.replace("Bearer ", "").strip()
    if token not in _active_tokens:
        raise HTTPException(status_code=401, detail="Token không hợp lệ hoặc đã hết hạn.")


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
    """Xóa toàn bộ cache khi dữ liệu thay đổi."""
    _df_cache.update(df=None, settings=None, mtime=0.0, path="")
    _overview_cache.update(data=None, mtime=0.0)


def _refresh_data() -> Optional[Any]:
    """Nạp / làm mới dữ liệu tồn kho từ file Excel mới nhất."""
    _invalidate_caches()

    latest_file = get_latest_data_file()
    if latest_file is None:
        _runtime["current_file"] = "N/A"
        _runtime["file_time"] = "N/A"
        _runtime["last_refresh"] = "N/A"
        return None

    settings = load_settings()
    df = DataService.load_data(latest_file, settings.get("thresholds"))

    mtime = latest_file.stat().st_mtime
    _runtime["current_file"] = latest_file.name
    _runtime["file_time"] = datetime.fromtimestamp(mtime, tz=VN_TZ).strftime("%d/%m/%Y %H:%M:%S")
    _runtime["last_refresh"] = datetime.now(VN_TZ).strftime("%d/%m/%Y %H:%M:%S")

    # Lưu cache
    _df_cache.update(df=df, settings=settings, mtime=mtime, path=str(latest_file))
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


app = FastAPI(title="CPC1 - Cảnh báo Hạn dùng", lifespan=lifespan)

# Mount static & template files
STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

TEMPLATES_DIR = BASE_DIR / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


# ─── Root: Serve index.html via Jinja2 ────────────────────────────────────────
@app.get("/")
async def root(request: Request):
    index_template = TEMPLATES_DIR / "index.html"
    if index_template.exists():
        return templates.TemplateResponse(request=request, name="index.html")
    return JSONResponse({"error": "Frontend chưa được build. Không tìm thấy templates/index.html."}, status_code=404)


# ─── Serve static assets từ root path (relative refs trong index.html) ────────
@app.get("/app.js")
async def serve_app_js():
    return FileResponse(str(STATIC_DIR / "app.js"), media_type="application/javascript")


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
    if file_path.is_relative_to(templates_dir) and file_path.exists() and file_path.is_file():
        return FileResponse(str(file_path))
    raise HTTPException(status_code=404, detail="File not found")


# ─── Data Management: Refresh & Upload ───────────────────────────────────────
@app.post("/api/data/refresh")
async def api_refresh_data():
    """Làm mới dữ liệu từ file Excel tồn kho mới nhất trong hệ thống."""
    df = await asyncio.to_thread(_refresh_data)
    if df is None:
        return JSONResponse({"success": False, "message": "Không tìm thấy file dữ liệu tồn kho nào trong thư mục data/.", "file_info": _runtime})
    return JSONResponse({"success": True, "message": "Đã làm mới dữ liệu tồn kho thành công!", "file_info": _runtime})


@app.post("/api/data/upload")
async def api_upload_data(
    file: UploadFile = File(...),
    last_modified: Optional[int] = Form(None)
):
    """Tải lên file Excel tồn kho mới (.xlsx / .xls), lưu trữ an toàn và nạp dữ liệu ngay lập tức."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="Vui lòng chọn một file Excel hợp lệ.")
    
    ext = Path(file.filename).suffix.lower()
    if ext not in [".xlsx", ".xls"]:
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ file Excel (.xlsx, .xls).")
    
    ensure_data_dir()
    content = await file.read()
    
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="File tải lên rỗng (0 bytes).")
    if len(content) > 25 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Dung lượng file vượt quá giới hạn cho phép (25MB).")
    
    safe_name = "".join(c for c in file.filename if c.isalnum() or c in ("-", "_", "."))
    timestamp_str = datetime.now(VN_TZ).strftime("%Y%m%d_%H%M%S")
    target_path = DATA_DIR / f"Bao_cao_ton_kho_{timestamp_str}_{safe_name}"
    
    try:
        with open(target_path, "wb") as f:
            f.write(content)
        if last_modified:
            mtime_sec = last_modified / 1000.0
            os.utime(target_path, (mtime_sec, mtime_sec))
    except Exception as e:
        logger.error(f"Lỗi khi lưu file upload vào {target_path}: {e}")
        raise HTTPException(status_code=500, detail=f"Lỗi lưu trữ file trên máy chủ: {e}")
    
    try:
        df = await asyncio.to_thread(_refresh_data)
        if df is None:
            raise HTTPException(status_code=500, detail="Không thể phân tích dữ liệu từ file vừa tải lên.")
    except Exception as e:
        logger.error(f"Lỗi khi phân tích cấu trúc file Excel: {e}")
        raise HTTPException(status_code=400, detail=f"File Excel không đúng cấu trúc báo cáo tồn kho: {e}")
        
    return {
        "success": True,
        "message": f"Đã tải lên và nạp thành công {len(df):,} dòng từ file {file.filename}!",
        "file_info": _runtime,
        "rows_count": len(df),
    }


# ═══════════════════════════════════════════════════════════════════════════════
#  API DATA ENDPOINTS
# ═══════════════════════════════════════════════════════════════════════════════

def _load_df():
    """Helper nạp DataFrame từ cache RAM. Chỉ đọc đĩa khi cache trống."""
    # Trả về cache nếu còn hợp lệ
    if _df_cache["df"] is not None:
        latest_file = get_latest_data_file()
        if latest_file and latest_file.stat().st_mtime == _df_cache["mtime"]:
            return _df_cache["df"], _df_cache["settings"]

    # Cache miss hoặc file đã thay đổi → reload
    df = _refresh_data()
    if df is None:
        return None, load_settings()
    return df, _df_cache["settings"]


def _get_overview_sync() -> dict:
    """Hàm đồng bộ xử lý dữ liệu tổng quan (có cache RAM)."""
    # Trả về cache nếu dữ liệu chưa thay đổi
    if _overview_cache["data"] is not None and _df_cache["mtime"] == _overview_cache["mtime"]:
        # Cập nhật next_sync (luôn thay đổi theo thời gian thực)
        cached = _overview_cache["data"]
        scheduler = get_scheduler_service()
        cached["file_info"]["next_sync"] = scheduler.get_next_run_time("data_fetch")
        return cached

    df, settings = _load_df()
    if df is None:
        return {"has_data": False, "file_info": _runtime}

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
        for _, row in top10.iterrows():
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
    _label_map["no_date"] = "no_date"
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
        short_df = df[df[InventoryColumns.MONTHS_REMAINING] <= yellow_limit].sort_values(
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
            export_df = df[df[InventoryColumns.MONTHS_REMAINING] <= yellow_limit].sort_values(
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


@app.post("/api/auth/unlock")
async def api_auth_unlock(req: UnlockRequest):
    """Xác thực mật khẩu admin bằng constant-time so khớp và trả về session token."""
    settings = load_settings()
    admin_pw = settings.get("admin_password", "admin")

    if secrets.compare_digest(req.password.strip(), admin_pw):
        token = secrets.token_urlsafe(32)
        _active_tokens.add(token)
        return {"success": True, "token": token}

    return {"success": False, "message": "Mật khẩu không chính xác!"}


@app.post("/api/auth/lock")
async def api_auth_lock(authorization: Optional[str] = Header(None)):
    """Hủy session token (khóa lại cài đặt)."""
    if authorization:
        token = authorization.replace("Bearer ", "").strip()
        _active_tokens.discard(token)
    return {"success": True}


@app.get("/api/settings")
async def api_get_settings(authorization: Optional[str] = Header(None)):
    """Lấy cấu hình hiện tại đã che giấu mật khẩu (yêu cầu xác thực)."""
    _verify_token(authorization)
    settings = get_masked_settings()
    return {"success": True, "settings": settings}


@app.post("/api/settings")
async def api_save_settings(request: Request, authorization: Optional[str] = Header(None)):
    """Lưu cấu hình mới, bảo toàn secrets khi bị mask (yêu cầu xác thực)."""
    _verify_token(authorization)
    body = await request.json()
    await asyncio.to_thread(save_settings, body)

    # Cập nhật scheduler với cấu hình mới
    get_scheduler_service().update_schedules(body)
    await asyncio.to_thread(_refresh_data)

    return {"success": True, "message": "Đã lưu cài đặt thành công!"}


@app.post("/api/settings/reset")
async def api_reset_settings(authorization: Optional[str] = Header(None)):
    """Khôi phục cài đặt mặc định (yêu cầu xác thực)."""
    _verify_token(authorization)
    await asyncio.to_thread(save_settings, DEFAULT_SETTINGS)
    get_scheduler_service().update_schedules(DEFAULT_SETTINGS)
    await asyncio.to_thread(_refresh_data)
    return {"success": True, "message": "Đã khôi phục cài đặt mặc định!"}


# ═══════════════════════════════════════════════════════════════════════════════
#  API SCRAPER & EMAIL
# ═══════════════════════════════════════════════════════════════════════════════
MASKED_SECRET = "******"


@app.post("/api/scraper/fetch")
async def api_scraper_fetch(request: Request, authorization: Optional[str] = Header(None)):
    """Tải dữ liệu từ NetSuite (yêu cầu xác thực, có Mutex Lock chống mở nhiều Chrome gây OOM)."""
    _verify_token(authorization)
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
async def api_scraper_test(request: Request, authorization: Optional[str] = Header(None)):
    """Test đăng nhập NetSuite (yêu cầu xác thực, kiểm soát Concurrency Lock)."""
    _verify_token(authorization)
    if _scraper_lock.locked():
        return JSONResponse(
            status_code=409,
            content={"success": False, "message": "Trình duyệt đang bận xử lý tác vụ khác. Vui lòng chờ!"}
        )

    async with _scraper_lock:
        from services.scraper_service import NetSuiteScraperService
        body = await request.json()

        # Resolve mật khẩu masked
        email = body.get("email", "")
        pwd = body.get("password", "")
        url = body.get("url", "")
        if pwd == MASKED_SECRET:
            real_settings = load_settings()
            pwd = real_settings.get("netsuite", {}).get("password", "")

        def _do_test_login(email: str, pwd: str, url: str) -> dict:
            try:
                with NetSuiteScraperService(
                    email=email,
                    password=pwd,
                    url=url,
                ) as scraper:
                    if scraper.login():
                        return {"success": True, "message": "Đăng nhập NetSuite thành công!"}
                    return {"success": False, "message": "Đăng nhập thất bại. Kiểm tra lại email/mật khẩu."}
            except Exception as e:
                return {"success": False, "message": f"Lỗi: {str(e)}"}

        return await asyncio.to_thread(
            _do_test_login,
            email,
            pwd,
            url,
        )


@app.post("/api/email/test")
async def api_email_test(request: Request, authorization: Optional[str] = Header(None)):
    """Gửi email test (yêu cầu xác thực, chạy luồng riêng tránh treo event loop)."""
    _verify_token(authorization)
    from services.email_service import send_alert_notification
    body = await request.json()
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
    uvicorn.run("app:app", host="0.0.0.0", port=8002, reload=True)
