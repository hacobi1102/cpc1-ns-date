"""
core/config.py - Quản lý nạp, lưu cấu hình settings.json và tích hợp biến môi trường Railway.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from .constants import DEFAULT_THRESHOLDS, EXPORT_FILE_PREFIXES
from .exceptions import ConfigError
from .logger import setup_logger

logger = setup_logger("Config")

# Đường dẫn thư mục gốc và file
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SETTINGS_FILE = DATA_DIR / "settings.json"
FALLBACK_SETTINGS_FILE = BASE_DIR / "settings.json"

# Cấu hình mặc định của hệ thống
DEFAULT_SETTINGS: Dict[str, Any] = {
    "netsuite": {
        "email": "",
        "password": "",
        "url": "https://9363397.app.netsuite.com/app/common/custom/custrecordentry.nl?staticunlayered=T&cf=307&rectype=1259&whence=&whence=",
    },
    "thresholds": DEFAULT_THRESHOLDS.copy(),
    "email": {
        "mode": "google_sheets_webhook",
        "sender_email": "autocpc1@gmail.com",
        "google_sheets_webhook_url": "",
        "gmail_api": {
            "client_id": "",
            "client_secret": "",
            "refresh_token": "",
        },
        "recipients": [],
        "subject_template": "[CPC1] Cảnh báo hạn dùng thuốc - {date}",
        "dashboard_url": "https://han.kdcpc1.com",
    },
    "schedule": {
        "data_fetch": {
            "enabled": False,
            "frequency": "daily",
            "time": "06:00",
            "times": ["06:00", "", ""],
            "day_of_week": "monday",
        },
        "email_send": {
            "enabled": False,
            "frequency": "daily",
            "time": "07:00",
            "day_of_week": "monday",
        },
    },
    "admin_password": "admin",
}


def ensure_data_dir() -> Path:
    """Tạo thư mục data nếu chưa tồn tại và trả về Path."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DATA_DIR


def _deep_merge(base: dict, override: dict) -> dict:
    """Deep merge 2 dictionary, override luôn có độ ưu tiên cao hơn."""
    result = base.copy()
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _set_nested(d: dict, keys: Tuple[str, ...], value: Any) -> None:
    """Set giá trị nested trong dictionary theo tuple đường dẫn."""
    for key in keys[:-1]:
        d = d.setdefault(key, {})
    d[keys[-1]] = value


def load_settings() -> Dict[str, Any]:
    """
    Nạp cấu hình hệ thống:
    1. Lấy từ DEFAULT_SETTINGS làm gốc
    2. Ghi đè bằng nội dung từ settings.json (nếu có)
    3. Ghi đè bằng biến môi trường (ưu tiên cao nhất cho Cloud/Railway)
    """
    settings = DEFAULT_SETTINGS.copy()

    # 1. Đọc từ settings.json (ưu tiên trong thư mục data/ nếu gắn Volume persistent)
    target_file = SETTINGS_FILE if SETTINGS_FILE.exists() else FALLBACK_SETTINGS_FILE
    if target_file.exists():
        try:
            with open(target_file, "r", encoding="utf-8") as f:
                saved = json.load(f)
                settings = _deep_merge(settings, saved)
        except Exception as e:
            logger.warning(f"Không thể đọc file settings.json từ {target_file}, sử dụng mặc định: {e}")

    # 2. Ghi đè bằng environment variables
    env_mappings = {
        "NETSUITE_EMAIL": ("netsuite", "email"),
        "NETSUITE_PASSWORD": ("netsuite", "password"),
        "NETSUITE_URL": ("netsuite", "url"),
        "EMAIL_MODE": ("email", "mode"),
        "GMAIL_SENDER": ("email", "sender_email"),
        "GMAIL_WEBHOOK_URL": ("email", "google_sheets_webhook_url"),
        "GOOGLE_SHEETS_WEBHOOK_URL": ("email", "google_sheets_webhook_url"),
        "DASHBOARD_URL": ("email", "dashboard_url"),
        "GMAIL_CLIENT_ID": ("email", "gmail_api", "client_id"),
        "GMAIL_CLIENT_SECRET": ("email", "gmail_api", "client_secret"),
        "GMAIL_REFRESH_TOKEN": ("email", "gmail_api", "refresh_token"),
        "EMAIL_RECIPIENTS": ("email", "recipients"),
        "RED_MONTHS": ("thresholds", "red_months"),
        "ORANGE_MONTHS": ("thresholds", "orange_months"),
        "YELLOW_MONTHS": ("thresholds", "yellow_months"),
        "ADMIN_PASSWORD": ("admin_password",),
    }

    for env_key, path in env_mappings.items():
        env_value = os.environ.get(env_key)
        if env_value:
            if env_key == "EMAIL_RECIPIENTS":
                env_value = [e.strip() for e in env_value.split(",") if e.strip()]
            elif env_key in ("RED_MONTHS", "ORANGE_MONTHS", "YELLOW_MONTHS"):
                try:
                    env_value = int(env_value)
                except ValueError:
                    continue
            _set_nested(settings, path, env_value)

    return settings


def get_masked_settings(settings: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Trả về bản sao settings đã che giấu mật khẩu và tokens nhạy cảm."""
    if settings is None:
        settings = load_settings()
    masked = copy.deepcopy(settings)

    if "netsuite" in masked:
        pw = masked["netsuite"].get("password", "")
        masked["netsuite"]["has_password"] = bool(pw)
        masked["netsuite"]["password"] = "******" if pw else ""

    if "email" in masked and "gmail_api" in masked["email"]:
        gapi = masked["email"]["gmail_api"]
        if gapi.get("client_secret"):
            gapi["has_client_secret"] = True
            gapi["client_secret"] = "******"
        if gapi.get("refresh_token"):
            gapi["has_refresh_token"] = True
            gapi["refresh_token"] = "******"

    if "admin_password" in masked:
        masked["admin_password"] = "******"

    return masked


def save_settings(new_settings: Dict[str, Any]) -> None:
    """Lưu cấu hình hệ thống vào settings.json trong data/ và root, bảo toàn secrets khi bị mask."""
    ensure_data_dir()
    current = load_settings()
    settings = _deep_merge(current, new_settings)

    # Nếu client gửi lại masked ("******") hoặc rỗng, bảo toàn mật khẩu hiện tại trong server
    ns_pw = new_settings.get("netsuite", {}).get("password", "")
    if ns_pw in ("******", ""):
        settings.setdefault("netsuite", {})["password"] = current.get("netsuite", {}).get("password", "")

    gmail_api = new_settings.get("email", {}).get("gmail_api", {})
    if gmail_api.get("client_secret") == "******":
        settings.setdefault("email", {}).setdefault("gmail_api", {})["client_secret"] = (
            current.get("email", {}).get("gmail_api", {}).get("client_secret", "")
        )
    if gmail_api.get("refresh_token") == "******":
        settings.setdefault("email", {}).setdefault("gmail_api", {})["refresh_token"] = (
            current.get("email", {}).get("gmail_api", {}).get("refresh_token", "")
        )

    admin_pw = new_settings.get("admin_password")
    if admin_pw in ("******", "", None):
        settings["admin_password"] = current.get("admin_password", "admin")

    try:
        # Lưu vào data/settings.json (được bảo toàn nếu gắn Railway Volume)
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
        # Lưu bản backup ở thư mục gốc
        with open(FALLBACK_SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
        logger.info("Đã lưu cấu hình vào settings.json thành công (đã bảo toàn secrets).")
    except Exception as e:
        logger.error(f"Lỗi khi lưu settings.json: {e}")
        raise ConfigError(f"Không thể lưu cấu hình: {e}") from e


def get_latest_data_file() -> Optional[Path]:
    """
    Tìm file Excel tồn kho mới nhất trong thư mục data hoặc thư mục gốc.
    Tự động bỏ qua các file export báo cáo (canh_bao_*, han_dung_ngan_*, export_*).
    """
    ensure_data_dir()

    def _is_valid_data_file(f: Path) -> bool:
        return not f.name.startswith(EXPORT_FILE_PREFIXES) and f.suffix.lower() in [".xlsx", ".xls"]

    # 1. Tìm trong thư mục data/
    excel_files = [f for f in DATA_DIR.glob("*.xls*") if _is_valid_data_file(f)]

    # 2. Nếu không có trong data/, tìm ở thư mục gốc
    if not excel_files:
        excel_files = [f for f in BASE_DIR.glob("*.xls*") if _is_valid_data_file(f)]

    if not excel_files:
        return None

    # Trả về file có thời gian chỉnh sửa mới nhất
    return max(excel_files, key=lambda f: f.stat().st_mtime)
