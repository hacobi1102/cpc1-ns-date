"""
tests/test_data_service.py - Kiểm thử tự động cho dịch vụ xử lý dữ liệu tồn kho CPC1.
"""

from datetime import datetime
import pandas as pd
import pytest

from core.constants import AlertLevel, InventoryColumns
from services.data_service import DataService, classify_alert_level


def test_classify_alert_level_standard():
    """Kiểm tra phân loại hạn dùng theo các mốc chuẩn."""
    thresholds = {"red_months": 3, "orange_months": 6, "yellow_months": 12}

    # Đã hết hạn (<= 0 tháng)
    assert classify_alert_level(0.0, thresholds) == AlertLevel.EXPIRED.value
    assert classify_alert_level(-1.5, thresholds) == AlertLevel.EXPIRED.value

    # Mức đỏ: <= 3 tháng
    assert classify_alert_level(1.0, thresholds) == AlertLevel.RED.value
    assert classify_alert_level(3.0, thresholds) == AlertLevel.RED.value

    # Mức cam: <= 6 tháng
    assert classify_alert_level(3.1, thresholds) == AlertLevel.ORANGE.value
    assert classify_alert_level(6.0, thresholds) == AlertLevel.ORANGE.value

    # Mức vàng: <= 12 tháng
    assert classify_alert_level(6.1, thresholds) == AlertLevel.YELLOW.value
    assert classify_alert_level(12.0, thresholds) == AlertLevel.YELLOW.value

    # Mức xanh: > 12 tháng
    assert classify_alert_level(12.1, thresholds) == AlertLevel.GREEN.value
    assert classify_alert_level(24.0, thresholds) == AlertLevel.GREEN.value

    # Không có dữ liệu hạn dùng (NaN) -> Trả về None
    assert classify_alert_level(float("nan"), thresholds) is None


def test_get_summary_calculation():
    """Kiểm tra tính toán chỉ số thống kê tổng quan (Unique UPC cho total_items)."""
    df = pd.DataFrame({
        InventoryColumns.UPC_CODE: ["UPC01", "UPC01", "UPC02"],  # 2 unique UPCs across 3 rows
        InventoryColumns.ITEM_NAME: ["Thuốc A Lô 1", "Thuốc A Lô 2", "Thuốc B"],
        InventoryColumns.ON_HAND: [100, 200, 300],
        InventoryColumns.AVAILABLE: [90, 180, 270],
        InventoryColumns.DAYS_REMAINING: [30, 120, 500],
        InventoryColumns.ALERT_LEVEL: [AlertLevel.RED.value, AlertLevel.ORANGE.value, AlertLevel.GREEN.value],
    })

    summary = DataService.get_summary(df)

    assert summary["total_items"] == 2  # 2 unique UPCs
    assert summary["total_lots"] == 3   # 3 rows/lots
    assert summary["total_on_hand"] == 600.0
    assert summary["total_available"] == 540.0
    assert summary["alert_counts"][AlertLevel.RED.value] == 1
    assert summary["alert_counts"][AlertLevel.ORANGE.value] == 1
    assert summary["alert_counts"][AlertLevel.GREEN.value] == 1
    assert summary["alert_counts"][AlertLevel.EXPIRED.value] == 0


def test_filter_data():
    """Kiểm tra chức năng lọc dữ liệu đa tiêu chí."""
    df = pd.DataFrame({
        InventoryColumns.ITEM_NAME: ["Paracetamol 500mg", "Amoxicillin 250mg", "Seduxen 5mg"],
        InventoryColumns.UPC_CODE: ["PARA01", "AMOX02", "SEDU03"],
        InventoryColumns.BUSINESS_CENTER: ["TTKD Hà Nội", "TTKD Hà Nội", "TTKD HCM"],
        InventoryColumns.LOCATION: ["Kho A", "Kho B", "Kho A"],
        InventoryColumns.STATUS: ["Được xuất hàng", "Biệt trữ", "Được xuất hàng"],
        InventoryColumns.ALERT_LEVEL: [AlertLevel.RED.value, AlertLevel.YELLOW.value, AlertLevel.RED.value],
    })

    # Lọc theo Trung tâm kinh doanh
    f1 = DataService.filter_data(df, business_center="TTKD Hà Nội")
    assert len(f1) == 2

    # Lọc theo Kho
    f2 = DataService.filter_data(df, location="Kho A")
    assert len(f2) == 2

    # Lọc theo Mức cảnh báo
    f3 = DataService.filter_data(df, alert_level=AlertLevel.RED.value)
    assert len(f3) == 2

    # Tìm kiếm theo tên thuốc
    f4 = DataService.filter_data(df, search_text="paracetamol")
    assert len(f4) == 1
    assert f4.iloc[0][InventoryColumns.ITEM_NAME] == "Paracetamol 500mg"

    # Tìm kiếm theo mã UPC
    f5 = DataService.filter_data(df, search_text="SEDU")
    assert len(f5) == 1
    assert f5.iloc[0][InventoryColumns.ITEM_NAME] == "Seduxen 5mg"


def test_export_to_excel_buffer():
    """Kiểm tra xuất file Excel định dạng chuyên nghiệp ra BytesIO."""
    df = pd.DataFrame({
        InventoryColumns.ALERT_LEVEL: [AlertLevel.RED.value, AlertLevel.GREEN.value],
        InventoryColumns.ITEM_NAME: ["Thuốc A", "Thuốc B"],
        InventoryColumns.UPC_CODE: ["UPC01", "UPC02"],
        InventoryColumns.EXPIRATION_DATE_STR: ["15/09/2026", "20/12/2027"],
        InventoryColumns.DAYS_REMAINING: [20, 480],
        InventoryColumns.MONTHS_REMAINING: [0.7, 15.8],
        InventoryColumns.ON_HAND: [500, 1200],
        InventoryColumns.AVAILABLE: [450, 1100],
        InventoryColumns.STATUS: ["Được xuất hàng", "Được xuất hàng"],
        InventoryColumns.LOCATION: ["Kho Hà Nội", "Kho HCM"],
    })

    buffer = DataService.export_to_excel_buffer(df, report_title="TEST BÁO CÁO")
    assert buffer is not None
    assert buffer.getbuffer().nbytes > 1000

    # Đọc lại kiểm tra nội dung
    read_df = pd.read_excel(buffer, skiprows=3)
    assert len(read_df) == 2
    assert "Tên thuốc" in read_df.columns


def test_df_to_records_json_compliant():
    """Kiểm tra _df_to_records chuyển đổi NaN thành None và xử lý đúng kiểu dữ liệu."""
    from app import _df_to_records

    df = pd.DataFrame([
        {
            InventoryColumns.ALERT_LEVEL: AlertLevel.RED.value,
            InventoryColumns.ITEM_NAME: "Thuốc Test A",
            InventoryColumns.DAYS_REMAINING: 15.0,
            InventoryColumns.MONTHS_REMAINING: 0.5,
            InventoryColumns.ON_HAND: 100.0,
            InventoryColumns.AVAILABLE: 90.0,
        },
        {
            InventoryColumns.ALERT_LEVEL: AlertLevel.GREEN.value,
            InventoryColumns.ITEM_NAME: "Thuốc Test B",
            InventoryColumns.DAYS_REMAINING: float("nan"),
            InventoryColumns.MONTHS_REMAINING: float("nan"),
            InventoryColumns.ON_HAND: float("nan"),
            InventoryColumns.AVAILABLE: float("nan"),
        },
    ])

    records = _df_to_records(df)
    assert len(records) == 2

    # Row 1 có giá trị
    assert records[0][InventoryColumns.DAYS_REMAINING] == 15
    assert records[0][InventoryColumns.MONTHS_REMAINING] == 0.5
    assert records[0]["alert_label"] == "🔴 Nguy hiểm"

    # Row 2 có NaN chuyển thành None
    assert records[1][InventoryColumns.DAYS_REMAINING] is None
    assert records[1][InventoryColumns.MONTHS_REMAINING] is None
    assert records[1][InventoryColumns.ON_HAND] is None
    assert records[1]["alert_label"] == "🟢 An toàn"
