"""
tests/test_security_and_api.py - Kiểm thử bảo mật, che giấu credentials và các FastAPI API endpoints.
"""

import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from app import app
from core.config import get_masked_settings, save_settings, load_settings, DEFAULT_SETTINGS


@pytest.fixture
def client():
    """Tạo TestClient cho FastAPI app."""
    return TestClient(app)


def test_get_masked_settings():
    """Kiểm tra việc che giấu thông tin xác thực nhạy cảm."""
    raw = {
        "netsuite": {"email": "user@cpc1.com", "password": "SecretPassword123"},
        "email": {
            "gmail_api": {
                "client_id": "client_id_123",
                "client_secret": "secret_abc",
                "refresh_token": "refresh_xyz",
            }
        },
        "admin_password": "supersecretpassword",
    }
    masked = get_masked_settings(raw)

    assert masked["netsuite"]["password"] == "******"
    assert masked["netsuite"]["has_password"] is True
    assert masked["email"]["gmail_api"]["client_secret"] == "******"
    assert masked["email"]["gmail_api"]["refresh_token"] == "******"
    assert masked["admin_password"] == "******"
    assert masked["netsuite"]["email"] == "user@cpc1.com"


def test_save_settings_preserves_masked_secrets(tmp_path, monkeypatch):
    """Kiểm tra khi client gửi lại ****** thì server không ghi đè mất mật khẩu cũ."""
    fake_settings = tmp_path / "settings.json"
    initial = {
        "netsuite": {"email": "user@cpc1.com", "password": "OriginalPassword123"},
        "admin_password": "RealAdminPassword",
        "thresholds": {"red_months": 3, "orange_months": 6, "yellow_months": 12},
    }
    with open(fake_settings, "w", encoding="utf-8") as f:
        json.dump(initial, f)

    import core.config as cfg_mod
    monkeypatch.setattr(cfg_mod, "SETTINGS_FILE", fake_settings)
    monkeypatch.setattr(cfg_mod, "FALLBACK_SETTINGS_FILE", fake_settings)

    # Client gửi cập nhật với password mask "******"
    payload = {
        "netsuite": {"email": "updated@cpc1.com", "password": "******"},
        "admin_password": "******",
    }
    save_settings(payload)

    # Kiểm tra lại nội dung sau lưu
    loaded = load_settings()
    assert loaded["netsuite"]["email"] == "updated@cpc1.com"
    assert loaded["netsuite"]["password"] == "OriginalPassword123"
    assert loaded["admin_password"] == "RealAdminPassword"


def test_api_auth_unlock_flow(client):
    """Kiểm tra xác thực mật khẩu admin và bảo vệ endpoint có xác thực."""
    # Thử mật khẩu sai
    res_wrong = client.post("/api/auth/unlock", json={"password": "wrong_password_xyz"})
    assert res_wrong.status_code == 200
    assert res_wrong.json()["success"] is False

    # Thử truy cập settings khi chưa có token
    res_unauth = client.get("/api/settings")
    assert res_unauth.status_code == 401

    # Thử với token giả
    res_bad_token = client.get("/api/settings", headers={"Authorization": "Bearer fake_token"})
    assert res_bad_token.status_code == 401


def test_api_public_endpoints(client):
    """Kiểm tra các endpoint đọc dữ liệu công khai."""
    res_overview = client.get("/api/overview")
    assert res_overview.status_code == 200
    assert "has_data" in res_overview.json()

    res_filters = client.get("/api/filters")
    assert res_filters.status_code == 200
    assert "alert_levels" in res_filters.json()

    res_short = client.get("/api/short-expiry")
    assert res_short.status_code == 200
    assert "items" in res_short.json()

    res_details = client.get("/api/details")
    assert res_details.status_code == 200
    assert "items" in res_details.json()


def test_template_path_traversal_blocked(client):
    """Kiểm tra chặn Path Traversal trong /templates/{filename}."""
    res = client.get("/templates/../app.py")
    assert res.status_code in (404, 400)


def test_root_serves_jinja2_template(client):
    """Kiểm tra root / phục vụ template Jinja2 với đầy đủ navbar, KPI, và toast container."""
    res = client.get("/")
    assert res.status_code == 200
    html = res.text
    assert "CPC1 - Tồn kho & Hạn sử dụng" in html
    assert "toast-container" in html
    assert "modal-upload" in html
    assert "tab-overview" in html
    assert "tab-short-expiry" in html
    assert "tab-details" in html
    assert "tab-settings" in html


def test_api_data_refresh(client):
    """Kiểm tra endpoint POST /api/data/refresh."""
    res = client.post("/api/data/refresh")
    assert res.status_code == 200
    data = res.json()
    assert "success" in data
    assert "file_info" in data


def test_api_data_upload_validation(client):
    """Kiểm tra kiểm soát định dạng và tính hợp lệ khi upload file Excel."""
    # 1. Từ chối file không phải Excel (.txt)
    res_bad_ext = client.post(
        "/api/data/upload",
        files={"file": ("test.txt", b"dummy content", "text/plain")}
    )
    assert res_bad_ext.status_code == 400
    assert "Excel" in res_bad_ext.json()["detail"]

    # 2. Từ chối file rỗng (0 bytes)
    res_empty = client.post(
        "/api/data/upload",
        files={"file": ("empty.xlsx", b"", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    )
    assert res_empty.status_code == 400
    assert "rỗng" in res_empty.json()["detail"]
