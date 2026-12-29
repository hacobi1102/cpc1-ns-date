"""
services/scheduler_service.py - Quản lý lập lịch tự động tác vụ lấy dữ liệu NetSuite và gửi email cảnh báo.
Sử dụng APScheduler BackgroundScheduler với múi giờ Asia/Ho_Chi_Minh.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from core.config import DATA_DIR, ensure_data_dir, load_settings
from core.logger import setup_logger

logger = setup_logger("SchedulerService")
LOG_FILE: Path = DATA_DIR / "scheduler_log.json"
_log_lock = threading.Lock()


def _parse_time(time_str: str) -> Tuple[int, int]:
    """Parse chuỗi HH:MM thành (hour, minute)."""
    try:
        parts = time_str.split(":")
        return int(parts[0]), int(parts[1])
    except Exception:
        return 6, 0


class TaskSchedulerService:
    """Quản lý các tác vụ nền theo lịch trình."""

    _instance: Optional["TaskSchedulerService"] = None

    def __init__(self, timezone_str: str = "Asia/Ho_Chi_Minh"):
        self.timezone_str = timezone_str
        self.scheduler = BackgroundScheduler(timezone=timezone_str)
        self.jobs: Dict[str, Any] = {}
        self.is_running = False

    @classmethod
    def get_instance(cls) -> "TaskSchedulerService":
        """Lấy singleton instance của TaskSchedulerService."""
        if cls._instance is None:
            cls._instance = TaskSchedulerService()
        return cls._instance

    def start(self) -> None:
        """Khởi động BackgroundScheduler nếu chưa chạy."""
        if not self.is_running:
            try:
                self.scheduler.start()
                self.is_running = True
                logger.info("TaskSchedulerService đã khởi động thành công.")
            except Exception as e:
                logger.error(f"Lỗi khởi động TaskSchedulerService: {e}")

    def shutdown(self) -> None:
        """Dừng scheduler an toàn."""
        if self.is_running:
            try:
                self.scheduler.shutdown(wait=False)
                self.is_running = False
                logger.info("TaskSchedulerService đã dừng.")
            except Exception as e:
                logger.warning(f"Lỗi khi dừng scheduler: {e}")

    def update_schedules(self, settings: Optional[Dict[str, Any]] = None) -> None:
        """Cập nhật lịch trình các tác vụ dựa trên cấu hình settings.json."""
        if settings is None:
            settings = load_settings()

        schedule_cfg = settings.get("schedule", {})

        # 1. Cập nhật tác vụ cào dữ liệu NetSuite
        data_fetch_cfg = schedule_cfg.get("data_fetch", {})
        for jid in list(self.jobs.keys()):
            if jid == "data_fetch" or jid.startswith("data_fetch_"):
                self._remove_job(jid)

        if data_fetch_cfg.get("enabled", False):
            freq = data_fetch_cfg.get("frequency", "daily")
            day_of_week = data_fetch_cfg.get("day_of_week", "monday") if freq == "weekly" else None
            times_list = data_fetch_cfg.get("times")
            if not times_list or not isinstance(times_list, list):
                t_str = data_fetch_cfg.get("time", "06:00")
                times_list = [t_str] if t_str else ["06:00"]

            valid_times = [t.strip() for t in times_list if t and isinstance(t, str) and t.strip()]
            if not valid_times:
                valid_times = ["06:00"]

            if freq == "hourly":
                self._schedule_job("data_fetch", self._run_data_fetch_job, freq, "00:00", None)
            elif freq == "weekly":
                self._schedule_job("data_fetch", self._run_data_fetch_job, freq, valid_times[0], day_of_week)
            else:
                for idx, t in enumerate(valid_times[:3], 1):
                    jid = "data_fetch" if idx == 1 else f"data_fetch_{idx}"
                    self._schedule_job(jid, self._run_data_fetch_job, freq, t, None)

        # 2. Cập nhật tác vụ gửi email cảnh báo
        email_send_cfg = schedule_cfg.get("email_send", {})
        if email_send_cfg.get("enabled", False):
            freq = email_send_cfg.get("frequency", "daily")
            t_str = email_send_cfg.get("time", "07:00")
            day_of_week = email_send_cfg.get("day_of_week", "monday") if freq == "weekly" else None
            self._schedule_job("email_send", self._run_email_send_job, freq, t_str, day_of_week)
        else:
            self._remove_job("email_send")

    def _schedule_job(
        self,
        job_id: str,
        func: Any,
        frequency: str,
        time_str: str,
        day_of_week: Optional[str] = None
    ) -> None:
        """Đăng ký hoặc cập nhật một cron job."""
        hour, minute = _parse_time(time_str)

        if frequency == "hourly":
            trigger = CronTrigger(minute=0, timezone=self.timezone_str)
        elif frequency == "weekly" and day_of_week:
            dow_map = {
                "monday": "mon", "tuesday": "tue", "wednesday": "wed",
                "thursday": "thu", "friday": "fri", "saturday": "sat", "sunday": "sun"
            }
            cron_dow = dow_map.get(day_of_week.lower(), "mon")
            trigger = CronTrigger(hour=hour, minute=minute, day_of_week=cron_dow, timezone=self.timezone_str)
        else:
            trigger = CronTrigger(hour=hour, minute=minute, timezone=self.timezone_str)

        try:
            if self.scheduler.get_job(job_id):
                self.scheduler.reschedule_job(job_id, trigger=trigger)
                logger.info(f"Đã cập nhật lịch trình '{job_id}' ({frequency} lúc {time_str}).")
            else:
                self.scheduler.add_job(
                    func,
                    trigger=trigger,
                    id=job_id,
                    max_instances=1,
                    coalesce=True,
                    misfire_grace_time=300,
                    replace_existing=True,
                )
                logger.info(f"Đã lên lịch mới cho '{job_id}' ({frequency} lúc {time_str}).")
            self.jobs[job_id] = trigger
        except Exception as e:
            logger.error(f"Lỗi khi lên lịch '{job_id}': {e}")

    def get_next_run_time(self, job_id: str = "data_fetch") -> Optional[str]:
        """Lấy thời điểm thực thi tiếp theo sớm nhất của một job theo định dạng DD/MM/YYYY HH:MM."""
        try:
            matched_runs = []
            for j in self.scheduler.get_jobs():
                if j.id == job_id or j.id.startswith(f"{job_id}_"):
                    if j.next_run_time:
                        matched_runs.append(j.next_run_time)

            if matched_runs:
                earliest = min(matched_runs)
                return earliest.strftime("%d/%m/%Y %H:%M")
        except Exception as e:
            logger.debug(f"Không thể lấy next_run_time cho '{job_id}': {e}")
        return None

    def _remove_job(self, job_id: str) -> None:
        """Hủy một tác vụ khỏi lịch trình."""
        try:
            if self.scheduler.get_job(job_id):
                self.scheduler.remove_job(job_id)
            self.jobs.pop(job_id, None)
            logger.info(f"Đã hủy tác vụ lịch trình: {job_id}")
        except Exception as e:
            logger.debug(f"Lỗi khi hủy job '{job_id}': {e}")

    def _run_data_fetch_job(self) -> None:
        """Thực thi tác vụ cào dữ liệu định kỳ."""
        from services.scraper_service import run_scraper_task
        logger.info("[Scheduler] Bắt đầu tác vụ tự động cào dữ liệu NetSuite...")
        success, message = run_scraper_task()
        if success:
            try:
                from services.data_service import DataService
                DataService.load_data()
                logger.info("[Scheduler] Đã tự động nạp lại dữ liệu cache sau khi cào thành công.")
            except Exception as e:
                logger.warning(f"[Scheduler] Không thể nạp lại dữ liệu cache: {e}")
        self._record_execution_log("data_fetch", success, message)

    def _run_email_send_job(self) -> None:
        """Thực thi tác vụ gửi email cảnh báo định kỳ."""
        from services.email_service import send_alert_notification
        logger.info("[Scheduler] Bắt đầu tác vụ tự động gửi email cảnh báo...")
        success, message = send_alert_notification()
        self._record_execution_log("email_send", success, message)

    @staticmethod
    def _record_execution_log(task_type: str, success: bool, message: str) -> None:
        """Ghi nhận lịch sử thực thi tác vụ vào data/scheduler_log.json."""
        ensure_data_dir()
        entry = {
            "timestamp": datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%d/%m/%Y %H:%M:%S"),
            "task_type": "Tải dữ liệu NetSuite" if task_type == "data_fetch" else "Gửi email cảnh báo",
            "status": "Thành công" if success else "Thất bại",
            "message": message,
        }
        with _log_lock:
            try:
                logs = []
                if LOG_FILE.exists():
                    with open(LOG_FILE, "r", encoding="utf-8") as f:
                        logs = json.load(f)
                logs.append(entry)
                # Giữ tối đa 50 log gần nhất
                logs = logs[-50:]
                with open(LOG_FILE, "w", encoding="utf-8") as f:
                    json.dump(logs, f, ensure_ascii=False, indent=2)
            except Exception as e:
                logger.warning(f"Không thể ghi scheduler log: {e}")


def get_scheduler_service() -> TaskSchedulerService:
    """Lấy đối tượng quản lý lịch trình singleton."""
    return TaskSchedulerService.get_instance()


def get_scheduler_execution_log() -> List[Dict[str, Any]]:
    """Đọc danh sách lịch sử thực thi từ data/scheduler_log.json."""
    if not LOG_FILE.exists():
        return []
    with _log_lock:
        try:
            with open(LOG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
