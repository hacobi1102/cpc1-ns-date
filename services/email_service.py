"""
services/email_service.py - Dịch vụ gửi email thông báo cảnh báo hạn dùng thuốc qua Google Sheets Webhook hoặc Gmail API v1.
Sử dụng Jinja2 render template HTML tách biệt từ templates/alert_email.html.
"""

from __future__ import annotations

import base64
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import pandas as pd
from jinja2 import Environment, FileSystemLoader

from core.config import BASE_DIR, load_settings
from core.constants import ALERT_COLORS, AlertLevel, InventoryColumns
from core.exceptions import EmailDeliveryError
from core.logger import setup_logger
from services.data_service import DataService

logger = setup_logger("EmailService")
TEMPLATES_DIR = BASE_DIR / "templates"


class EmailService:
    """Quản lý tạo nội dung và gửi email cảnh báo qua Google Sheets Webhook hoặc Gmail API."""

    def __init__(
        self,
        sender_email: str = "autocpc1@gmail.com",
        mode: str = "google_sheets_webhook",
        google_sheets_webhook_url: str = "",
        gmail_api: Optional[Dict[str, str]] = None,
    ):
        self.sender_email = sender_email.strip() if sender_email else "autocpc1@gmail.com"
        self.mode = mode.strip().lower()
        self.google_sheets_webhook_url = google_sheets_webhook_url.strip()
        self.gmail_api = gmail_api or {}

        # Khởi tạo Jinja2 template engine
        self.jinja_env = Environment(
            loader=FileSystemLoader(str(TEMPLATES_DIR)),
            autoescape=True
        )

    def render_html_content(
        self,
        summary: Dict[str, Any],
        critical_df: pd.DataFrame,
        dashboard_url: str = "https://han.kdcpc1.com",
        thresholds: Optional[Dict[str, int]] = None
    ) -> str:
        """Render nội dung email HTML từ template Jinja2."""
        total_lots = summary.get("total_lots", summary.get("total_items", 0))
        alert_counts = summary.get("alert_counts", {})

        th = thresholds or {}
        red_limit = th.get("red_months", 3)
        orange_limit = th.get("orange_months", 6)
        yellow_limit = th.get("yellow_months", 12)

        level_defs = [
            {"key": AlertLevel.EXPIRED.value, "desc": "Hết hạn", "color": "#6e6e6e"},
            {"key": AlertLevel.RED.value, "desc": f"≤ {red_limit} tháng", "color": "#ff4444"},
            {"key": AlertLevel.ORANGE.value, "desc": f"≤ {orange_limit} tháng", "color": "#ff8c00"},
            {"key": AlertLevel.YELLOW.value, "desc": f"≤ {yellow_limit} tháng", "color": "#ffd700"},
            {"key": AlertLevel.GREEN.value, "desc": f"> {yellow_limit} tháng", "color": "#28a745"},
        ]

        clean_names = {
            AlertLevel.EXPIRED.value: "Hết hạn",
            AlertLevel.RED.value: "Nguy hiểm",
            AlertLevel.ORANGE.value: "Cảnh báo",
            AlertLevel.YELLOW.value: "Lưu ý",
            AlertLevel.GREEN.value: "An toàn",
        }

        # Helper định dạng số kiểu Việt Nam (dấu chấm phân cách hàng nghìn, dấu phẩy thập phân)
        def _vn(n: int) -> str:
            return f"{n:,}".replace(",", ".")

        def _vn_pct(val: float) -> str:
            return f"{val:.1f}%".replace(".", ",")

        summary_levels = []
        for ldef in level_defs:
            k = ldef["key"]
            cnt = alert_counts.get(k, 0)
            pct = _vn_pct(cnt / total_lots * 100) if total_lots > 0 else "0,0%"
            cfg = ALERT_COLORS.get(k, {})
            summary_levels.append({
                "label": clean_names.get(k, k),
                "bg": cfg.get("hex", "#cccccc"),
                "desc": ldef["desc"],
                "count": _vn(cnt),
                "percent": pct,
                "color": ldef["color"],
            })

        # Chuẩn bị danh sách thuốc nguy hiểm (Top 10)
        critical_rows = []
        if critical_df is not None and not critical_df.empty:
            for _, r in critical_df.head(10).iterrows():
                on_hand_val = r.get(InventoryColumns.ON_HAND, 0)
                critical_rows.append({
                    "item_name": str(r.get(InventoryColumns.ITEM_NAME, "N/A")),
                    "exp_date": str(r.get(InventoryColumns.EXPIRATION_DATE_STR, "-")),
                    "days_remaining": int(r.get(InventoryColumns.DAYS_REMAINING, 0)) if pd.notna(r.get(InventoryColumns.DAYS_REMAINING)) else 0,
                    "on_hand": _vn(int(on_hand_val)) if pd.notna(on_hand_val) else "0",
                    "location": str(r.get(InventoryColumns.LOCATION, "-")),
                })

        try:
            template = self.jinja_env.get_template("alert_email.html")
            return template.render(
                report_date=datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%d/%m/%Y %H:%M"),
                total_lots=_vn(total_lots),
                summary_levels=summary_levels,
                critical_items=critical_rows,
                dashboard_url=dashboard_url,
            )
        except Exception as e:
            logger.error(f"Lỗi khi render template email: {e}")
            raise

    def _build_mime_message(
        self,
        recipients: List[str],
        subject: str,
        html_body: str,
        attachment_path: Optional[Union[str, Path]] = None,
    ) -> MIMEMultipart:
        """Đóng gói thông điệp MIME multipart."""
        msg = MIMEMultipart("alternative")
        msg["From"] = f"CPC1 Alert <{self.sender_email}>"
        msg["To"] = ", ".join(recipients)
        msg["Subject"] = subject
        msg.attach(MIMEText(html_body, "html", "utf-8"))

        if attachment_path:
            att_path = Path(attachment_path)
            if att_path.exists() and att_path.is_file():
                try:
                    with open(att_path, "rb") as f:
                        part = MIMEBase("application", "octet-stream")
                        part.set_payload(f.read())
                    encoders.encode_base64(part)
                    part.add_header("Content-Disposition", f"attachment; filename={att_path.name}")
                    msg.attach(part)
                    logger.info(f"Đã đính kèm file: {att_path.name}")
                except Exception as e:
                    logger.warning(f"Không thể đính kèm file '{att_path}': {e}")
        return msg

    def send_email(
        self,
        recipients: List[str],
        subject: str,
        html_body: str,
        attachment_path: Optional[Union[str, Path]] = None,
    ) -> bool:
        """Gửi email HTML qua Google Sheets Webhook hoặc Gmail API v1."""
        if not recipients:
            raise EmailDeliveryError("Danh sách người nhận trống.")

        valid_recipients = [r.strip() for r in recipients if r.strip() and "@" in r]
        if not valid_recipients:
            raise EmailDeliveryError("Không có địa chỉ email người nhận hợp lệ.")

        # 1. Gửi qua Google Gmail API OAuth 2.0 (HTTPS Port 443)
        refresh_token = self.gmail_api.get("refresh_token") or os.getenv("GMAIL_REFRESH_TOKEN", "")
        client_id = self.gmail_api.get("client_id") or os.getenv("GMAIL_CLIENT_ID", "")
        client_secret = self.gmail_api.get("client_secret") or os.getenv("GMAIL_CLIENT_SECRET", "")

        if self.mode == "gmail_api" or (refresh_token and client_id and client_secret and not self.google_sheets_webhook_url):
            msg = self._build_mime_message(valid_recipients, subject, html_body, attachment_path)
            return self._send_via_gmail_api(msg, valid_recipients, client_id, client_secret, refresh_token)

        # 2. Gửi qua Google Sheets Webhook (mặc định)
        webhook_url = self.google_sheets_webhook_url or os.getenv("GMAIL_WEBHOOK_URL", "") or os.getenv("GOOGLE_SHEETS_WEBHOOK_URL", "")
        return self._send_via_google_sheets_webhook(webhook_url, valid_recipients, subject, html_body)

    def _send_via_google_sheets_webhook(
        self,
        webhook_url: str,
        valid_recipients: List[str],
        subject: str,
        html_body: str,
    ) -> bool:
        """Gửi email và ghi log tự động qua Google Apps Script Webhook."""
        import requests

        if not webhook_url:
            raise EmailDeliveryError(
                "Chưa cấu hình Google Sheets Webhook URL. "
                "Vui lòng dán Webhook URL vào Tab Cài đặt hoặc biến môi trường GMAIL_WEBHOOK_URL."
            )

        payload = {
            "recipients": valid_recipients,
            "subject": subject,
            "html_body": html_body,
        }

        # Encode bằng ensure_ascii=True để chuyển emoji và tiếng Việt thành chuỗi \uXXXX chuẩn 7-bit ASCII,
        # giúp Google Apps Script (V8 JS Engine) parse 100% chính xác, không bao giờ bị lỗi ô vuông 
        json_data = json.dumps(payload, ensure_ascii=True)

        try:
            logger.info("Đang gửi email qua Google Apps Script Webhook (HTTPS Port 443)...")
            resp = requests.post(
                webhook_url,
                data=json_data,
                headers={"Content-Type": "application/json; charset=utf-8"},
                timeout=35,
                allow_redirects=True
            )

            if resp.status_code == 200:
                try:
                    result = resp.json()
                except ValueError as e:
                    raise EmailDeliveryError("Webhook không trả JSON xác nhận gửi email.") from e
                if isinstance(result, dict) and result.get("status") == "success":
                    logger.info("Google Apps Script xác nhận gửi thành công.")
                    return True
                raise EmailDeliveryError("Webhook không xác nhận gửi thành công.")
            raise EmailDeliveryError(f"Google Webhook trả mã HTTP {resp.status_code}.")

        except Exception as e:
            if isinstance(e, EmailDeliveryError):
                raise
            logger.error(f"Lỗi kết nối tới Google Sheets Webhook: {e}")
            raise EmailDeliveryError(f"Lỗi kết nối Google Sheets Webhook: {e}") from e

    def _send_via_gmail_api(
        self,
        msg: MIMEMultipart,
        valid_recipients: List[str],
        client_id: str,
        client_secret: str,
        refresh_token: str,
    ) -> bool:
        """Gửi email trực tiếp bằng Google Gmail REST API v1 qua cổng 443 HTTPS."""
        try:
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build

            if not client_id or not client_secret or not refresh_token:
                raise EmailDeliveryError(
                    "Thiếu thông tin Google OAuth (Client ID, Client Secret hoặc Refresh Token)."
                )

            logger.info("Đang kết nối Google Gmail API v1 (HTTPS Port 443)...")
            creds = Credentials(
                token=None,
                refresh_token=refresh_token.strip(),
                token_uri="https://oauth2.googleapis.com/token",
                client_id=client_id.strip(),
                client_secret=client_secret.strip(),
                scopes=["https://www.googleapis.com/auth/gmail.send"],
            )

            service = build("gmail", "v1", credentials=creds, cache_discovery=False)
            raw_message = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
            body = {"raw": raw_message}

            service.users().messages().send(userId="me", body=body).execute()
            logger.info(f"Đã gửi email thành công qua Google Gmail API tới {len(valid_recipients)} người nhận từ {self.sender_email}.")
            return True

        except Exception as e:
            logger.error(f"Lỗi khi gửi email qua Google Gmail API: {e}")
            raise EmailDeliveryError(f"Lỗi Google Gmail API: {e}") from e


def send_alert_notification(
    settings: Optional[Dict[str, Any]] = None,
    df: Optional[pd.DataFrame] = None
) -> Tuple[bool, str]:
    """Hàm nghiệp vụ hoàn chỉnh: nạp dữ liệu -> tạo nội dung -> gửi email cảnh báo từ tài khoản Gmail chính chủ."""
    if settings is None:
        settings = load_settings()

    email_cfg = settings.get("email", {})
    mode = email_cfg.get("mode", "google_sheets_webhook").strip().lower()
    sender = email_cfg.get("sender_email", "autocpc1@gmail.com").strip()
    webhook_url = email_cfg.get("google_sheets_webhook_url", "").strip()
    gmail_api_cfg = email_cfg.get("gmail_api", {})
    recipients = email_cfg.get("recipients", [])
    subject_tmpl = email_cfg.get("subject_template", "[CPC1] Cảnh báo hạn dùng thuốc - {date}")
    dashboard_url = email_cfg.get("dashboard_url", "https://han.kdcpc1.com").strip()

    if not recipients:
        return False, "Danh sách email người nhận đang trống."

    thresholds = settings.get("thresholds", {})

    try:
        if df is None:
            path, df, skipped = DataService.load_latest_valid(thresholds)
            if skipped:
                return False, "File tồn kho mới không hợp lệ; chưa gửi email để tránh báo cáo sai."

        summary = DataService.get_summary(df)

        # Lấy Top 10 thuốc sắp hết hạn sớm nhất (xếp hạng hạn ngắn nhất toàn bộ tồn kho)
        if InventoryColumns.DAYS_REMAINING in df.columns:
            critical_df = df[df[InventoryColumns.DAYS_REMAINING].notna()].sort_values(by=InventoryColumns.DAYS_REMAINING, ascending=True).head(10)
        elif InventoryColumns.EXPIRATION_DATE in df.columns:
            critical_df = df.sort_values(by=InventoryColumns.EXPIRATION_DATE, ascending=True).head(10)
        else:
            critical_df = df.head(10)

        service = EmailService(
            sender_email=sender,
            mode=mode,
            google_sheets_webhook_url=webhook_url,
            gmail_api=gmail_api_cfg,
        )
        html_body = service.render_html_content(summary, critical_df, dashboard_url=dashboard_url, thresholds=thresholds)

        today_str = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%d/%m/%Y")
        subject = subject_tmpl.replace("{date}", today_str)

        success = service.send_email(recipients, subject, html_body)
        if success:
            return True, f"Đã gửi email cảnh báo thành công tới {len(recipients)} người nhận từ {sender}."

        return False, "Không thể gửi email."

    except Exception as e:
        logger.error(f"Lỗi trong quy trình gửi email cảnh báo: {e}", exc_info=True)
        return False, f"Lỗi gửi email: {str(e)}"
