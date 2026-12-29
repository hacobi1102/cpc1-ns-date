"""
tests/test_config.py - Kiểm thử tự động cho module quản lý cấu hình core/config.py.
"""

from core.config import DEFAULT_SETTINGS, _deep_merge, _set_nested


def test_deep_merge():
    """Kiểm tra logic deep merge cấu hình."""
    base = {
        "netsuite": {"email": "old@example.com", "url": "https://example.com"},
        "thresholds": {"red": 3, "orange": 6}
    }
    override = {
        "netsuite": {"email": "new@example.com"},
        "thresholds": {"red": 2}
    }

    merged = _deep_merge(base, override)

    assert merged["netsuite"]["email"] == "new@example.com"
    assert merged["netsuite"]["url"] == "https://example.com"
    assert merged["thresholds"]["red"] == 2
    assert merged["thresholds"]["orange"] == 6


def test_set_nested():
    """Kiểm tra logic gán giá trị lồng nhau."""
    d = {}
    _set_nested(d, ("thresholds", "red_months"), 5)
    assert d["thresholds"]["red_months"] == 5

    _set_nested(d, ("admin_password",), "secret123")
    assert d["admin_password"] == "secret123"


def test_scheduler_multi_times():
    """Kiểm tra lập lịch nhiều khung giờ và parse thời gian."""
    from services.scheduler_service import TaskSchedulerService, _parse_time
    assert _parse_time("06:30") == (6, 30)
    assert _parse_time("invalid") == (6, 0)

    svc = TaskSchedulerService.get_instance()
    cfg = {
        "schedule": {
            "data_fetch": {
                "enabled": True,
                "frequency": "daily",
                "times": ["06:00", "12:00", "18:00"],
                "day_of_week": "monday"
            },
            "email_send": {"enabled": False}
        }
    }
    svc.update_schedules(cfg)
    assert "data_fetch" in svc.jobs
    assert "data_fetch_2" in svc.jobs
    assert "data_fetch_3" in svc.jobs

    # Dọn dẹp tắt job sau test
    cfg["schedule"]["data_fetch"]["enabled"] = False
    svc.update_schedules(cfg)
    assert "data_fetch" not in svc.jobs
    assert "data_fetch_2" not in svc.jobs
    assert "data_fetch_3" not in svc.jobs
