"""
core/exceptions.py - Định nghĩa các ngoại lệ tùy chỉnh cho hệ thống CPC1.
"""

class CPC1BaseException(Exception):
    """Ngoại lệ cơ sở cho toàn bộ hệ thống CPC1."""
    pass


class ConfigError(CPC1BaseException):
    """Lỗi liên quan đến nạp hoặc lưu file cấu hình."""
    pass


class DataProcessingError(CPC1BaseException):
    """Lỗi phát sinh trong quá trình đọc hoặc chuyển đổi dữ liệu tồn kho."""
    pass


class DataFileNotFoundError(DataProcessingError):
    """Không tìm thấy file dữ liệu tồn kho hợp lệ."""
    pass


class ScraperError(CPC1BaseException):
    """Lỗi trong quá trình tự động hóa cào dữ liệu từ NetSuite."""
    pass


class NetSuiteLoginError(ScraperError):
    """Đăng nhập NetSuite thất bại do sai thông tin hoặc lỗi xác thực."""
    pass


class NetSuiteDownloadError(ScraperError):
    """Lỗi khi tải file báo cáo tồn kho từ NetSuite."""
    pass


class EmailDeliveryError(CPC1BaseException):
    """Lỗi khi gửi email thông báo qua SMTP."""
    pass


class SchedulerError(CPC1BaseException):
    """Lỗi trong quá trình lên lịch tác vụ nền."""
    pass
