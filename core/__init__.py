"""
CPC1 Core Package - Nền tảng cấu hình, hằng số và xử lý hệ thống.
"""

from .constants import (
    ALERT_COLORS,
    AlertLevel,
    InventoryColumns,
    DEFAULT_THRESHOLDS,
)
from .config import (
    BASE_DIR,
    DATA_DIR,
    SETTINGS_FILE,
    DEFAULT_SETTINGS,
    load_settings,
    save_settings,
    get_latest_data_file,
    ensure_data_dir,
)
from .logger import setup_logger, get_logger

__all__ = [
    "ALERT_COLORS",
    "AlertLevel",
    "InventoryColumns",
    "DEFAULT_THRESHOLDS",
    "BASE_DIR",
    "DATA_DIR",
    "SETTINGS_FILE",
    "DEFAULT_SETTINGS",
    "load_settings",
    "save_settings",
    "get_latest_data_file",
    "ensure_data_dir",
    "setup_logger",
    "get_logger",
]
