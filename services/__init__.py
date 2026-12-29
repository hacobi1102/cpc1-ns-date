"""CPC1 service exports, loaded lazily to avoid loading Selenium for data-only work."""
from importlib import import_module
_EXPORTS = {
    "DataService": "data_service", "load_inventory_data": "data_service",
    "get_inventory_summary": "data_service", "filter_inventory_data": "data_service",
    "NetSuiteScraperService": "scraper_service", "run_scraper_task": "scraper_service",
    "EmailService": "email_service", "send_alert_notification": "email_service",
    "TaskSchedulerService": "scheduler_service", "get_scheduler_service": "scheduler_service",
    "get_scheduler_execution_log": "scheduler_service",
}
__all__ = list(_EXPORTS)
def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(name)
    return getattr(import_module(f".{_EXPORTS[name]}",__name__),name)
