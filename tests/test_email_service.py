"""
tests/test_email_service.py - Kiểm thử dịch vụ email và đóng gói thông điệp Gmail API.
"""

import pandas as pd
from core.constants import AlertLevel, InventoryColumns
from services.email_service import EmailService


def test_build_mime_message():
    """Kiểm tra tạo đối tượng MIME multipart cho Gmail API & SMTP."""
    service = EmailService(sender_email="autocpc1@gmail.com")
    recipients = ["dungcpc1@gmail.com", "test@gmail.com"]
    subject = "[CPC1] Cảnh báo hạn dùng thuốc"
    html_body = "<h1>Cảnh báo thuốc</h1>"

    msg = service._build_mime_message(recipients, subject, html_body)

    assert msg["From"] == "CPC1 Alert <autocpc1@gmail.com>"
    assert msg["To"] == "dungcpc1@gmail.com, test@gmail.com"
    assert msg["Subject"] == subject


def test_render_html_content():
    """Kiểm tra render template HTML Jinja2."""
    service = EmailService(sender_email="autocpc1@gmail.com")
    summary = {
        "total_items": 10,
        "alert_counts": {
            AlertLevel.EXPIRED.value: 1,
            AlertLevel.RED.value: 2,
            AlertLevel.ORANGE.value: 3,
            AlertLevel.YELLOW.value: 4,
            AlertLevel.GREEN.value: 0,
        }
    }

    dummy_df = pd.DataFrame([{
        InventoryColumns.ITEM_NAME: "Thuốc A 500mg",
        InventoryColumns.EXPIRATION_DATE_STR: "01/10/2026",
        InventoryColumns.DAYS_REMAINING: 35,
        InventoryColumns.ON_HAND: 120,
        InventoryColumns.LOCATION: "Kho Hà Nội",
    }])

    html = service.render_html_content(summary, dummy_df)
    assert "Thuốc A 500mg" in html
    assert "Kho Hà Nội" in html
    assert "CPC1" in html


def test_send_via_google_sheets_webhook(monkeypatch):
    """Kiểm tra logic gửi request tới Google Sheets Apps Script Webhook."""
    service = EmailService(
        sender_email="autocpc1@gmail.com",
        mode="google_sheets_webhook",
        google_sheets_webhook_url="https://script.google.com/macros/s/TEST/exec"
    )

    class MockResponse:
        status_code = 200
        text = '{"status": "success"}'
        def json(self):
            return {"status": "success"}

    def mock_post(url, data=None, json=None, headers=None, timeout=None, allow_redirects=True):
        import json as json_lib
        assert url == "https://script.google.com/macros/s/TEST/exec"
        payload = json_lib.loads(data) if data else json
        assert payload["recipients"] == ["dungcpc1@gmail.com"]
        assert payload["subject"] == "Test Subject"
        return MockResponse()

    import requests
    monkeypatch.setattr(requests, "post", mock_post)

    success = service.send_email(
        recipients=["dungcpc1@gmail.com"],
        subject="Test Subject",
        html_body="<p>Test Body</p>"
    )
    assert success is True
