"""
core/config.py - Quản lý nạp, lưu cấu hình settings.json và tích hợp biến môi trường Railway.
"""

from __future__ import annotations

import copy
import json
import os
import tempfile
import threading
import re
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
    "admin_password": "",
}


def ensure_data_dir() -> Path:
    """Tạo thư mục data nếu chưa tồn tại và trả về Path."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DATA_DIR


def _deep_merge(base: dict, override: dict) -> dict:
    """Deep merge 2 dictionary, override luôn có độ ưu tiên cao hơn."""
    result = copy.deepcopy(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _set_nested(d: dict, keys: Tuple[str, ...], value: Any) -> None:
    """Set giá trị nested trong dictionary theo tuple đường dẫn."""
    for key in keys[:-1]:
        d = d.setdefault(key, {})
    d[keys[-1]] = value


_settings_lock = threading.RLock()


def load_settings(*, include_env: bool = True) -> Dict[str, Any]:
    """
    Nạp cấu hình hệ thống:
    1. Lấy từ DEFAULT_SETTINGS làm gốc
    2. Ghi đè bằng nội dung từ settings.json (nếu có)
    3. Ghi đè bằng biến môi trường (ưu tiên cao nhất cho Cloud/Railway)
    """
    settings = copy.deepcopy(DEFAULT_SETTINGS)

    # 1. Đọc từ settings.json (ưu tiên trong thư mục data/ nếu gắn Volume persistent)
    for target_file in dict.fromkeys((SETTINGS_FILE,FALLBACK_SETTINGS_FILE)):
        if not target_file.exists():
            continue
        try:
            with target_file.open("r",encoding="utf-8") as f:
                saved = json.load(f)
            if not isinstance(saved,dict):
                raise ValueError("Configuration must be object")
            settings = _deep_merge(settings,saved)
            break
        except (OSError, ValueError, TypeError):
            logger.warning("Không đọc được cấu hình chính hoặc dự phòng.")

    if not include_env:
        return settings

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


def _validate_settings(settings: dict) -> None:
    try:
        th = settings["thresholds"]
        limits = [th[k] for k in ("red_months", "orange_months", "yellow_months")]
        if any(type(x) is not int or not 1 <= x <= 120 for x in limits) or not limits[0] < limits[1] < limits[2]:
            raise ValueError("Ngưỡng cảnh báo phải là số nguyên tăng dần từ 1 đến 120.")
        for job in settings["schedule"].values():
            if type(job["enabled"]) is not bool or job["frequency"] not in ("daily", "weekly", "hourly"):
                raise ValueError("Lịch chạy không hợp lệ.")
            if job.get("day_of_week", "monday") not in ("monday","tuesday","wednesday","thursday","friday","saturday","sunday"):
                raise ValueError("Ngày chạy không hợp lệ.")
            times = job.get("times", [])
            if not isinstance(times, list) or len(times) > 3:
                raise ValueError("Tối đa 3 giờ chạy.")
            for t in [job.get("time", ""), *times]:
                if t and not (isinstance(t, str) and re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", t)):
                    raise ValueError("Giờ chạy phải theo HH:MM.")
        if not isinstance(settings["email"]["recipients"], list) or not all(isinstance(x,str) for x in settings["email"]["recipients"]):
            raise ValueError("Danh sách người nhận không hợp lệ.")
        for section in ("netsuite","email"):
            if not isinstance(settings[section], dict):
                raise ValueError("Cấu hình không hợp lệ.")
    except (KeyError, TypeError, AttributeError, ValueError) as e:
        raise ConfigError(str(e)) from e


def _atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, prefix=".settings-", suffix=".tmp", delete=False) as f:
            temp = Path(f.name)
            json.dump(value, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
        temp = None
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def save_settings(new_settings: Dict[str, Any]) -> None:
    """Persist only file configuration; environment secrets never get copied to disk."""
    if not isinstance(new_settings, dict):
        raise ConfigError("Cấu hình phải là JSON object.")
    with _settings_lock:
        ensure_data_dir()
        current = load_settings(include_env=False)
        settings = _deep_merge(current, new_settings)
        try:
            for section, key in [(("netsuite",), "password"), (("email","gmail_api"), "client_secret"), (("email","gmail_api"), "refresh_token")]:
                source = new_settings
                old = current
                dest = settings
                for k in section:
                    source = source.get(k, {})
                    old = old.get(k, {})
                    dest = dest[k]
                if source.get(key) in (None, "", "******"):
                    dest[key] = old.get(key, "")
            if new_settings.get("admin_password") in (None, "", "******"):
                settings["admin_password"] = current.get("admin_password", "")
            elif not isinstance(new_settings["admin_password"], str) or len(new_settings["admin_password"]) < 8 or new_settings["admin_password"].lower() == "admin":
                raise ConfigError("Mật khẩu mới phải có ít nhất 8 ký tự và không được là admin.")
            elif os.getenv("ADMIN_PASSWORD"):
                raise ConfigError("Mật khẩu đang được quản lý qua ADMIN_PASSWORD; đổi tại nơi triển khai.")
            for env_name in ("GMAIL_WEBHOOK_URL","GOOGLE_SHEETS_WEBHOOK_URL"):
                if os.getenv(env_name) and settings["email"]["google_sheets_webhook_url"] == os.getenv(env_name):
                    settings["email"]["google_sheets_webhook_url"] = current["email"].get("google_sheets_webhook_url","")
            _validate_settings(settings)
            _atomic_json(SETTINGS_FILE, settings)
        except (OSError, AttributeError, TypeError) as e:
            raise ConfigError("Không thể lưu cấu hình hợp lệ.") from e
        if FALLBACK_SETTINGS_FILE != SETTINGS_FILE:
            try:
                _atomic_json(FALLBACK_SETTINGS_FILE, settings)
            except OSError:
                logger.warning("Không thể cập nhật bản dự phòng; cấu hình chính đã được lưu.")
        logger.info("Đã lưu cấu hình an toàn.")


def iter_data_files() -> list[Path]:
    """Newest first; ignore office lock files and partial downloads."""
    ensure_data_dir()
    def candidates(directory):
        result = []
        for f in directory.glob("*.xls*"):
            try:
                if (f.is_file() and not f.name.startswith(("~$", ".", *EXPORT_FILE_PREFIXES))
                        and f.suffix.lower() in (".xlsx", ".xls")):
                    result.append((f.stat().st_mtime_ns, f.name, f))
            except OSError:
                continue
        return [f for _, _, f in sorted(result, reverse=True)]
    return candidates(DATA_DIR) + candidates(BASE_DIR)


def get_latest_data_file() -> Optional[Path]:
    """
    Tìm file Excel tồn kho mới nhất trong thư mục data hoặc thư mục gốc.
    Tự động bỏ qua các file export báo cáo (canh_bao_*, han_dung_ngan_*, export_*).
    """
    files = iter_data_files()
    return files[0] if files else None
