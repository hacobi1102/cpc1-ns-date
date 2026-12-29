"""
core/constants.py - Quản lý tập trung các hằng số, Enum và màu sắc hệ thống CPC1.
"""

from enum import Enum
from typing import Dict


class AlertLevel(str, Enum):
    """Định nghĩa các mức cảnh báo hạn dùng."""
    EXPIRED = "expired"
    RED = "red"
    ORANGE = "orange"
    YELLOW = "yellow"
    GREEN = "green"


class InventoryColumns:
    """Tên các cột trong dữ liệu tồn kho NetSuite và các cột tính toán mở rộng."""
    # Cột gốc từ file NetSuite
    BUSINESS_CENTER = "Business Center"
    LOCATION = "Location"
    UPC_CODE = "UPC Code"
    ITEM_NAME = "Item Name"
    INVENTORY_NUMBER = "Inventory Number"
    EXPIRATION_DATE = "Expiration Date"
    ON_HAND = "On Hand"
    AVAILABLE = "Available"
    STATUS = "Status"
    SUPPLIER_LOT_NUMBER = "Supplier Lot Number"

    # Cột tính toán mở rộng
    EXPIRATION_DATE_STR = "Expiration Date_str"
    DAYS_REMAINING = "days_remaining"
    MONTHS_REMAINING = "months_remaining"
    ALERT_LEVEL = "alert_level"


# Cấu hình màu sắc, nhãn hiển thị và mã màu Hex cho từng mức cảnh báo
ALERT_COLORS: Dict[str, Dict[str, str]] = {
    AlertLevel.EXPIRED.value: {
        "bg": "#6e6e6e",
        "text": "#ffffff",
        "label": "⚫ Hết hạn",
        "hex": "#6e6e6e",
    },
    AlertLevel.RED.value: {
        "bg": "#ff4444",
        "text": "#ffffff",
        "label": "🔴 Nguy hiểm",
        "hex": "#ff4444",
    },
    AlertLevel.ORANGE.value: {
        "bg": "#ff8c00",
        "text": "#ffffff",
        "label": "🟠 Cảnh báo",
        "hex": "#ff8c00",
    },
    AlertLevel.YELLOW.value: {
        "bg": "#ffd700",
        "text": "#000000",
        "label": "🟡 Lưu ý",
        "hex": "#ffd700",
    },
    AlertLevel.GREEN.value: {
        "bg": "#00c851",
        "text": "#ffffff",
        "label": "🟢 An toàn",
        "hex": "#00c851",
    },
    "no_date": {
        "bg": "#94a3b8",
        "text": "#ffffff",
        "label": "⚪ Chưa có hạn",
        "hex": "#94a3b8",
    },
}

# Ngưỡng cảnh báo mặc định (tính bằng tháng)
DEFAULT_THRESHOLDS = {
    "red_months": 3,
    "orange_months": 6,
    "yellow_months": 12,
}

# Tiền tố các file export cần bỏ qua khi tìm kiếm file dữ liệu tồn kho mới nhất
EXPORT_FILE_PREFIXES = ("canh_bao_", "han_dung_ngan_", "export_")
