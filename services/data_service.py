"""
services/data_service.py - Dịch vụ đọc, chuẩn hóa, phân loại hạn dùng và tính toán thống kê tồn kho CPC1.
"""

from __future__ import annotations

import io
import threading
import zipfile
import numpy as np
from datetime import datetime, date
from pathlib import Path
from typing import Any, Dict, Optional, Union
from zoneinfo import ZoneInfo

import pandas as pd

from core.config import get_latest_data_file, iter_data_files, load_settings
from core.constants import ALERT_COLORS, AlertLevel, InventoryColumns, DEFAULT_THRESHOLDS
from core.exceptions import DataFileNotFoundError, DataProcessingError
from core.logger import setup_logger

logger = setup_logger("DataService")
VIETNAM_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def get_current_vietnam_date() -> date:
    """Lấy ngày hiện tại theo múi giờ Việt Nam (Asia/Ho_Chi_Minh)."""
    return datetime.now(VIETNAM_TZ).date()


def classify_alert_level(
    months_remaining: float,
    thresholds: Optional[Dict[str, int]] = None
) -> Optional[str]:
    """
    Phân loại mức cảnh báo dựa trên số tháng còn lại:
    - expired: ≤ 0 tháng (⚫ Hết hạn)
    - red: 0 < m ≤ red_months (🔴 Nguy hiểm)
    - orange: red_months < m ≤ orange_months (🟠 Cảnh báo)
    - yellow: orange_months < m ≤ yellow_months (🟡 Lưu ý)
    - green: > yellow_months (🟢 An toàn)
    - None: Không có hạn dùng
    """
    if pd.isna(months_remaining):
        return None

    if months_remaining <= 0:
        return AlertLevel.EXPIRED.value

    if thresholds is None:
        thresholds = DEFAULT_THRESHOLDS

    red_limit = thresholds.get("red_months", 3)
    orange_limit = thresholds.get("orange_months", 6)
    yellow_limit = thresholds.get("yellow_months", 12)

    if months_remaining <= red_limit:
        return AlertLevel.RED.value
    elif months_remaining <= orange_limit:
        return AlertLevel.ORANGE.value
    elif months_remaining <= yellow_limit:
        return AlertLevel.YELLOW.value
    else:
        return AlertLevel.GREEN.value


def _parse_expiration_dates(series: pd.Series) -> pd.Series:
    """Parse chuỗi ngày hết hạn dạng DD/MM/YYYY sang kiểu datetime."""
    if pd.api.types.is_datetime64_any_dtype(series):
        return series

    # Explicit Vietnamese text dates, ISO dates and Excel serials; no locale guessing.
    def parse_one(value):
        if pd.isna(value) or str(value).strip() == "":
            return pd.NaT
        if isinstance(value, (datetime, date, pd.Timestamp)):
            return pd.Timestamp(value)
        text = str(value).strip()
        if isinstance(value, (int, float)) or text.isdigit():
            try:
                number = float(value)
                if 20000 <= number <= 100000:
                    return pd.Timestamp("1899-12-30") + pd.to_timedelta(number, unit="D")
            except (ValueError, OverflowError):
                pass
        for fmt in ("%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M:%S"):
            try:
                return pd.Timestamp(datetime.strptime(text, fmt))
            except ValueError:
                continue
        return pd.NaT
    parsed = pd.to_datetime(series.map(parse_one), errors="coerce")
    invalid = parsed.isna() & series.notna() & (series.astype(str).str.strip() != "")
    if invalid.any():
        raise DataProcessingError(f"{int(invalid.sum())} ngày hết hạn không đúng định dạng.")
    return parsed


# Cache dữ liệu trong RAM — key = (file_path, mtime, thresholds, today)
_data_cache: dict = {}
_cache_lock = threading.RLock()
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 200 * 1024 * 1024
REQUIRED_COLUMNS = {InventoryColumns.UPC_CODE, InventoryColumns.ITEM_NAME, InventoryColumns.EXPIRATION_DATE, InventoryColumns.ON_HAND, InventoryColumns.AVAILABLE}


def apply_expiration_status(df, today_str, thresholds):
    df = df.copy()
    days = (df[InventoryColumns.EXPIRATION_DATE].dt.floor('D') - pd.Timestamp(today_str)).dt.days
    df[InventoryColumns.DAYS_REMAINING] = days
    # Keep the existing 30.44-day convention, but classify using unrounded values.
    months = days / 30.44
    df[InventoryColumns.MONTHS_REMAINING] = months.round(1)
    conditions = [days.isna(), days <= 0, months <= thresholds['red_months'], months <= thresholds['orange_months'], months <= thresholds['yellow_months']]
    df[InventoryColumns.ALERT_LEVEL] = np.select(conditions, [None, 'expired','red','orange','yellow'], default='green')
    return df



def _load_data_cached(
    file_path_str: str,
    file_mtime: tuple,
    thresholds_tuple: tuple,
    today_str: str,
) -> pd.DataFrame:
    """Hàm nội bộ đọc và chuẩn hóa dữ liệu Excel, được cache trong RAM."""
    cache_key = (file_path_str, file_mtime, thresholds_tuple, today_str)
    if cache_key in _data_cache:
        return _data_cache[cache_key]

    path_obj = Path(file_path_str)
    if path_obj.stat().st_size > MAX_FILE_BYTES:
        raise DataProcessingError('File Excel vượt quá 25 MB.')
    if path_obj.suffix.lower() == '.xlsx':
        try:
            with zipfile.ZipFile(path_obj) as archive:
                if sum(x.file_size for x in archive.infolist()) > MAX_UNCOMPRESSED_BYTES:
                    raise DataProcessingError('File Excel giải nén quá lớn.')
        except zipfile.BadZipFile as e:
            raise DataProcessingError('File XLSX không hợp lệ.') from e
    # Ép kiểu rõ ràng các cột mã định danh để bảo toàn số 0 ở đầu (001234 -> "001234")
    dtype_spec = {
        InventoryColumns.UPC_CODE: str,
        InventoryColumns.INVENTORY_NUMBER: str,
        InventoryColumns.SUPPLIER_LOT_NUMBER: str,
        InventoryColumns.BUSINESS_CENTER: str,
        InventoryColumns.LOCATION: str,
        InventoryColumns.STATUS: str,
        InventoryColumns.ITEM_NAME: str,
    }
    try:
        df = pd.read_excel(path_obj, dtype=dtype_spec, engine="openpyxl" if path_obj.suffix.lower() == ".xlsx" else "xlrd")
    except Exception as e:
        raise DataProcessingError("Không thể đọc báo cáo Excel.") from e
    df.columns = [str(col).strip() for col in df.columns]
    missing = REQUIRED_COLUMNS - set(df.columns)
    if missing:
        raise DataProcessingError("Thiếu cột bắt buộc: " + ", ".join(sorted(missing)))

    # Chuẩn hóa các cột văn bản
    text_cols = [
        InventoryColumns.BUSINESS_CENTER,
        InventoryColumns.LOCATION,
        InventoryColumns.UPC_CODE,
        InventoryColumns.ITEM_NAME,
        InventoryColumns.INVENTORY_NUMBER,
        InventoryColumns.STATUS,
        InventoryColumns.SUPPLIER_LOT_NUMBER,
    ]
    for col in text_cols:
        if col in df.columns:
            df[col] = df[col].fillna("").astype(str).str.strip()

    df[InventoryColumns.EXPIRATION_DATE] = _parse_expiration_dates(df[InventoryColumns.EXPIRATION_DATE])
    df[InventoryColumns.EXPIRATION_DATE_STR] = df[InventoryColumns.EXPIRATION_DATE].dt.strftime("%d/%m/%Y").fillna("")
    for num_col in (InventoryColumns.ON_HAND, InventoryColumns.AVAILABLE):
        original = df[num_col]
        cleaned = original.astype(str).str.replace(",", "", regex=False).str.strip()
        values = pd.to_numeric(cleaned, errors="coerce")
        invalid = original.notna() & original.astype(str).str.strip().ne("") & (~np.isfinite(values))
        if invalid.any():
            raise DataProcessingError(f"{int(invalid.sum())} giá trị không hợp lệ tại {num_col}.")
        df[num_col] = values.fillna(0)
    thresholds_dict = dict(thresholds_tuple) if thresholds_tuple else DEFAULT_THRESHOLDS
    df = apply_expiration_status(df, today_str, thresholds_dict)

    # 4. Tạo chỉ mục tìm kiếm gộp siêu tốc (Pre-computed search index)
    search_parts = []
    if InventoryColumns.ITEM_NAME in df.columns:
        search_parts.append(df[InventoryColumns.ITEM_NAME].astype(str))
    if InventoryColumns.UPC_CODE in df.columns:
        search_parts.append(df[InventoryColumns.UPC_CODE].astype(str))
    if InventoryColumns.SUPPLIER_LOT_NUMBER in df.columns:
        search_parts.append(df[InventoryColumns.SUPPLIER_LOT_NUMBER].astype(str))

    if search_parts:
        merged_series = search_parts[0]
        for part in search_parts[1:]:
            merged_series = merged_series.str.cat(part, sep=" ")
        df["_search_index"] = merged_series.str.lower()
    else:
        df["_search_index"] = ""

    # Lưu cache và xóa cache cũ (giữ tối đa 3 entry)
    _data_cache[cache_key] = df
    if len(_data_cache) > 3:
        oldest = next(iter(_data_cache))
        _data_cache.pop(oldest, None)

    return df


class DataService:
    """Dịch vụ xử lý và truy vấn dữ liệu tồn kho."""

    @staticmethod
    def load_data(
        file_path: Union[str, Path, None] = None,
        thresholds: Optional[Dict[str, int]] = None
    ) -> pd.DataFrame:
        """
        Đọc và chuẩn hóa dữ liệu từ file Excel tồn kho (có cache RAM dùng chung):
        - Cache theo file mtime, cấu hình ngưỡng và ngày hiện tại
        - Trả về bản sao DataFrame độc lập sẵn sàng cho truy vấn
        """
        if file_path is None:
            return DataService.load_latest_valid(thresholds)[1]

        if file_path is None:
            raise DataFileNotFoundError("Không tìm thấy file Excel tồn kho nào trong thư mục data hoặc thư mục gốc.")

        path_obj = Path(file_path)
        if not path_obj.exists():
            raise DataFileNotFoundError(f"File không tồn tại: {path_obj}")

        if thresholds is None:
            thresholds = load_settings().get("thresholds", DEFAULT_THRESHOLDS)

        stat = path_obj.stat()
        mtime = (stat.st_mtime_ns, stat.st_size)
        th_tuple = tuple(sorted(thresholds.items())) if thresholds else ()
        today_str = str(get_current_vietnam_date())

        with _cache_lock:
            return _load_data_cached(str(path_obj.resolve()), mtime, th_tuple, today_str)

    @staticmethod
    def load_latest_valid(thresholds=None):
        skipped = 0
        for path in iter_data_files():
            try:
                return path, DataService.load_data(path, thresholds), skipped
            except (DataProcessingError, OSError, DataFileNotFoundError):
                skipped += 1
        raise DataFileNotFoundError('Không có báo cáo tồn kho hợp lệ.')

    @staticmethod
    def get_summary(df: pd.DataFrame) -> Dict[str, Any]:
        """
        Tính toán các chỉ số thống kê tổng hợp:
        - total_items: Tổng số mặt hàng
        - total_on_hand: Tổng số lượng tồn kho
        - total_available: Tổng số lượng khả dụng
        - alert_counts: Số lượng SKU theo từng mức cảnh báo
        - top_10_soonest: Top 10 thuốc có hạn dùng gần nhất
        """
        if df is None or df.empty:
            return {
                "total_items": 0,
                "total_on_hand": 0.0,
                "total_available": 0.0,
                "alert_counts": {level.value: 0 for level in AlertLevel},
                "top_10_soonest": pd.DataFrame(),
            }

        # Tổng số mặt hàng là Unique của mã UPC (Unique SKU/Sản phẩm)
        if InventoryColumns.UPC_CODE in df.columns:
            valid_upcs = df[InventoryColumns.UPC_CODE].astype(str).str.strip()
            valid_upcs = valid_upcs[valid_upcs != ""]
            total_items = int(valid_upcs.nunique()) if not valid_upcs.empty else len(df)
        elif InventoryColumns.ITEM_NAME in df.columns:
            valid_names = df[InventoryColumns.ITEM_NAME].astype(str).str.strip()
            valid_names = valid_names[valid_names != ""]
            total_items = int(valid_names.nunique()) if not valid_names.empty else len(df)
        else:
            total_items = len(df)

        total_lots = len(df)
        total_on_hand = float(df[InventoryColumns.ON_HAND].sum()) if InventoryColumns.ON_HAND in df.columns else 0.0
        total_available = float(df[InventoryColumns.AVAILABLE].sum()) if InventoryColumns.AVAILABLE in df.columns else 0.0

        # Đếm số lượng theo mức cảnh báo
        counts = df[InventoryColumns.ALERT_LEVEL].value_counts().to_dict() if InventoryColumns.ALERT_LEVEL in df.columns else {}
        alert_counts = {
            level.value: int(counts.get(level.value, 0))
            for level in [AlertLevel.EXPIRED, AlertLevel.RED, AlertLevel.ORANGE, AlertLevel.YELLOW, AlertLevel.GREEN]
        }

        # Top 10 sản phẩm sắp hết hạn sớm nhất
        if InventoryColumns.DAYS_REMAINING in df.columns:
            top_10 = df.sort_values(by=InventoryColumns.DAYS_REMAINING, ascending=True).head(10).copy()
        elif InventoryColumns.EXPIRATION_DATE in df.columns:
            top_10 = df.sort_values(by=InventoryColumns.EXPIRATION_DATE, ascending=True).head(10).copy()
        else:
            top_10 = df.head(10).copy()

        return {
            "total_items": total_items,
            "total_lots": total_lots,
            "total_on_hand": total_on_hand,
            "total_available": total_available,
            "alert_counts": alert_counts,
            "top_10_soonest": top_10,
        }

    @staticmethod
    def filter_data(
        df: pd.DataFrame,
        business_center: Optional[str] = None,
        location: Optional[str] = None,
        status: Optional[str] = None,
        alert_level: Optional[str] = None,
        search_text: Optional[str] = None,
    ) -> pd.DataFrame:
        """
        Lọc dữ liệu tồn kho đa tiêu chí:
        - Trung tâm kinh doanh, Kho, Trạng thái, Mức cảnh báo
        - Tìm kiếm theo Tên thuốc hoặc Mã UPC
        """
        if df is None or df.empty:
            return pd.DataFrame()

        filtered = df  # Boolean indexing tạo DF mới — không cần copy trước

        if business_center and InventoryColumns.BUSINESS_CENTER in filtered.columns:
            filtered = filtered[filtered[InventoryColumns.BUSINESS_CENTER] == business_center]

        if location and InventoryColumns.LOCATION in filtered.columns:
            filtered = filtered[filtered[InventoryColumns.LOCATION] == location]

        if status and InventoryColumns.STATUS in filtered.columns:
            filtered = filtered[filtered[InventoryColumns.STATUS] == status]

        if alert_level and InventoryColumns.ALERT_LEVEL in filtered.columns:
            filtered = filtered[filtered[InventoryColumns.ALERT_LEVEL] == alert_level]

        if search_text:
            st_clean = search_text.strip().lower()
            if "_search_index" in filtered.columns:
                filtered = filtered[filtered["_search_index"].str.contains(st_clean, na=False, regex=False)]
            else:
                name_match = (
                    filtered[InventoryColumns.ITEM_NAME].astype(str).str.lower().str.contains(st_clean, na=False, regex=False)
                    if InventoryColumns.ITEM_NAME in filtered.columns else pd.Series(False, index=filtered.index)
                )
                upc_match = (
                    filtered[InventoryColumns.UPC_CODE].astype(str).str.lower().str.contains(st_clean, na=False, regex=False)
                    if InventoryColumns.UPC_CODE in filtered.columns else pd.Series(False, index=filtered.index)
                )
                filtered = filtered[name_match | upc_match]

        return filtered

    @staticmethod
    def export_to_excel_buffer(
        df: pd.DataFrame,
        report_title: str = "CPC1 - BÁO CÁO CẢNH BÁO HẠN DÙNG THUỐC"
    ) -> io.BytesIO:
        """
        Xuất DataFrame ra file Excel với định dạng chuyên nghiệp:
        - Trả về io.BytesIO với con trỏ seek(0) sẵn sàng tải về
        """
        raw_bytes = _generate_excel_bytes(df, report_title)
        return io.BytesIO(raw_bytes)


def _generate_excel_bytes(
    df: pd.DataFrame,
    report_title: str = "CPC1 - BÁO CÁO CẢNH BÁO HẠN DÙNG THUỐC"
) -> bytes:
    """
    Hàm nội bộ tạo nội dung file Excel chuyên nghiệp dưới dạng bytes:
    - Banner tiêu đề nhận diện thương hiệu CPC1
    - Header màu xanh đậm chữ trắng nổi bật
    - Cột Cảnh báo có màu sắc chuẩn theo từng mức (Đỏ, Cam, Vàng, Xanh, Đen)
    - Cột số lượng định dạng phân cách hàng nghìn
    - Tự động căn chỉnh độ rộng cột và xen kẽ màu hàng
    """
    buffer = io.BytesIO()

    if df is None or df.empty:
        empty_df = pd.DataFrame()
        empty_df.to_excel(buffer, index=False)
        return buffer.getvalue()

    # Chuẩn bị mapping cột hiển thị
    display_mapping = [
        (InventoryColumns.ALERT_LEVEL, "Cảnh báo", 13, "center"),
        (InventoryColumns.ITEM_NAME, "Tên thuốc", 35, "left"),
        (InventoryColumns.UPC_CODE, "Mã UPC", 14, "center"),
        (InventoryColumns.EXPIRATION_DATE_STR, "Hạn dùng", 14, "center"),
        (InventoryColumns.DAYS_REMAINING, "Hạn (ngày)", 14, "int"),
        (InventoryColumns.MONTHS_REMAINING, "Hạn (tháng)", 14, "float"),
        (InventoryColumns.ON_HAND, "Tồn kho", 14, "int"),
        (InventoryColumns.AVAILABLE, "Khả dụng", 14, "int"),
        (InventoryColumns.STATUS, "Trạng thái", 18, "left"),
        (InventoryColumns.SUPPLIER_LOT_NUMBER, "Số lô NCC", 16, "left"),
        (InventoryColumns.LOCATION, "Kho", 24, "left"),
        (InventoryColumns.BUSINESS_CENTER, "Trung tâm kinh doanh", 22, "left"),
    ]

    # Chỉ lấy các cột thực sự có trong DataFrame
    cols_to_export = [item for item in display_mapping if item[0] in df.columns]

    with pd.ExcelWriter(buffer, engine="xlsxwriter", engine_kwargs={"options": {"strings_to_formulas": False, "strings_to_urls": False}}) as writer:
        workbook = writer.book
        sheet_name = "BaoCaoTonKho"
        worksheet = workbook.add_worksheet(sheet_name)
        writer.sheets[sheet_name] = worksheet

        # Cấu hình lưới hiển thị
        worksheet.hide_gridlines(False)

        # Các định dạng cell
        fmt_title = workbook.add_format({
            "bold": True,
            "font_size": 15,
            "font_color": "#1e3a5f",
            "align": "left",
            "valign": "vcenter",
            "font_name": "Segoe UI",
        })
        fmt_subtitle = workbook.add_format({
            "italic": True,
            "font_size": 9.5,
            "font_color": "#64748b",
            "align": "left",
            "valign": "vcenter",
            "font_name": "Segoe UI",
        })
        fmt_header = workbook.add_format({
            "bold": True,
            "font_size": 10.5,
            "font_color": "#ffffff",
            "bg_color": "#1e3a5f",
            "border": 1,
            "border_color": "#cbd5e1",
            "align": "center",
            "valign": "vcenter",
            "text_wrap": True,
            "font_name": "Segoe UI",
        })

        # Format dữ liệu chuẩn (đồng nhất fontsize 9)
        fmt_cell_left = workbook.add_format({"font_size": 9, "border": 1, "border_color": "#e2e8f0", "valign": "vcenter", "font_name": "Segoe UI"})
        fmt_cell_left_alt = workbook.add_format({"font_size": 9, "bg_color": "#f8fafc", "border": 1, "border_color": "#e2e8f0", "valign": "vcenter", "font_name": "Segoe UI"})

        fmt_cell_center = workbook.add_format({"font_size": 9, "border": 1, "border_color": "#e2e8f0", "align": "center", "valign": "vcenter", "font_name": "Segoe UI"})
        fmt_cell_center_alt = workbook.add_format({"font_size": 9, "bg_color": "#f8fafc", "border": 1, "border_color": "#e2e8f0", "align": "center", "valign": "vcenter", "font_name": "Segoe UI"})

        fmt_num_int = workbook.add_format({"font_size": 9, "border": 1, "border_color": "#e2e8f0", "align": "right", "valign": "vcenter", "num_format": "#,##0", "font_name": "Segoe UI"})
        fmt_num_int_alt = workbook.add_format({"font_size": 9, "bg_color": "#f8fafc", "border": 1, "border_color": "#e2e8f0", "align": "right", "valign": "vcenter", "num_format": "#,##0", "font_name": "Segoe UI"})

        fmt_num_float = workbook.add_format({"font_size": 9, "border": 1, "border_color": "#e2e8f0", "align": "right", "valign": "vcenter", "num_format": "#,##0.0", "font_name": "Segoe UI"})
        fmt_num_float_alt = workbook.add_format({"font_size": 9, "bg_color": "#f8fafc", "border": 1, "border_color": "#e2e8f0", "align": "right", "valign": "vcenter", "num_format": "#,##0.0", "font_name": "Segoe UI"})

        # Mức cảnh báo có màu nền nổi bật (đồng nhất fontsize 9)
        fmt_alert_expired = workbook.add_format({"bold": True, "font_size": 9, "font_color": "#ffffff", "bg_color": "#6e6e6e", "align": "center", "valign": "vcenter", "border": 1, "border_color": "#e2e8f0", "font_name": "Segoe UI"})
        fmt_alert_red = workbook.add_format({"bold": True, "font_size": 9, "font_color": "#ffffff", "bg_color": "#ef4444", "align": "center", "valign": "vcenter", "border": 1, "border_color": "#e2e8f0", "font_name": "Segoe UI"})
        fmt_alert_orange = workbook.add_format({"bold": True, "font_size": 9, "font_color": "#ffffff", "bg_color": "#f97316", "align": "center", "valign": "vcenter", "border": 1, "border_color": "#e2e8f0", "font_name": "Segoe UI"})
        fmt_alert_yellow = workbook.add_format({"bold": True, "font_size": 9, "font_color": "#78350f", "bg_color": "#fde047", "align": "center", "valign": "vcenter", "border": 1, "border_color": "#e2e8f0", "font_name": "Segoe UI"})
        fmt_alert_green = workbook.add_format({"bold": True, "font_size": 9, "font_color": "#ffffff", "bg_color": "#10b981", "align": "center", "valign": "vcenter", "border": 1, "border_color": "#e2e8f0", "font_name": "Segoe UI"})

        alert_format_map = {
            AlertLevel.EXPIRED.value: fmt_alert_expired,
            AlertLevel.RED.value: fmt_alert_red,
            AlertLevel.ORANGE.value: fmt_alert_orange,
            AlertLevel.YELLOW.value: fmt_alert_yellow,
            AlertLevel.GREEN.value: fmt_alert_green,
        }

        # 1. Vẽ Title Banner nhận diện thương hiệu CPC1
        worksheet.set_row(0, 28)
        worksheet.set_row(1, 18)
        worksheet.merge_range(0, 0, 0, len(cols_to_export) - 1, f"💊  {report_title}", fmt_title)

        now_vn = datetime.now(VIETNAM_TZ).strftime("%d/%m/%Y %H:%M:%S")
        subtitle_text = f"Thời điểm xuất báo cáo: {now_vn}  |  Tổng số dòng dữ liệu: {len(df):,}  |  Hệ thống CPC1 NetSuite"
        worksheet.merge_range(1, 0, 1, len(cols_to_export) - 1, subtitle_text, fmt_subtitle)

        # 2. Thiết lập độ rộng cột và viết Header (dòng index = 3)
        header_row = 3
        worksheet.set_row(header_row, 26)

        for col_idx, (_, col_name, width, _) in enumerate(cols_to_export):
            worksheet.set_column(col_idx, col_idx, width)
            worksheet.write(header_row, col_idx, col_name, fmt_header)

        # Cố định dòng tiêu đề khi cuộn (Freeze Panes)
        worksheet.freeze_panes(4, 0)

        # 3. Ghi dữ liệu dòng với màu sắc xen kẽ (Zebra striping)
        start_data_row = 4
        # Trích xuất dữ liệu cột dạng list để ghi nhanh (tránh iterrows chậm)
        col_data = {}
        for col_key, _, _, _ in cols_to_export:
            if col_key in df.columns:
                col_data[col_key] = df[col_key].tolist()
            else:
                col_data[col_key] = [""] * len(df)

        for r_offset in range(len(df)):
            row_idx = start_data_row + r_offset
            is_alt = (r_offset % 2 == 1)
            worksheet.set_row(row_idx, 20)

            for col_idx, (col_key, _, _, col_type) in enumerate(cols_to_export):
                val = col_data[col_key][r_offset]

                if col_key == InventoryColumns.ALERT_LEVEL:
                    fmt = alert_format_map.get(str(val), fmt_cell_center)
                    label = ALERT_COLORS.get(str(val), {}).get("label", str(val))
                    worksheet.write(row_idx, col_idx, label, fmt)

                else:
                    if col_type == "int":
                        try:
                            if pd.isna(val):
                                worksheet.write_blank(row_idx, col_idx, None, fmt_num_int_alt if is_alt else fmt_num_int)
                                continue
                            num_val = int(float(val))
                        except Exception:
                            num_val = 0
                        worksheet.write_number(row_idx, col_idx, num_val, fmt_num_int_alt if is_alt else fmt_num_int)

                    elif col_type == "float":
                        try:
                            if pd.isna(val):
                                worksheet.write_blank(row_idx, col_idx, None, fmt_num_float_alt if is_alt else fmt_num_float)
                                continue
                            f_val = round(float(val), 1)
                        except Exception:
                            f_val = 0.0
                        worksheet.write_number(row_idx, col_idx, f_val, fmt_num_float_alt if is_alt else fmt_num_float)

                    elif col_type == "center":
                        worksheet.write(row_idx, col_idx, str(val) if pd.notna(val) else "", fmt_cell_center_alt if is_alt else fmt_cell_center)

                    else:
                        worksheet.write(row_idx, col_idx, str(val) if pd.notna(val) else "", fmt_cell_left_alt if is_alt else fmt_cell_left)

    return buffer.getvalue()


# Aliases tương thích hàm cũ
load_inventory_data = DataService.load_data
get_inventory_summary = DataService.get_summary
filter_inventory_data = DataService.filter_data

