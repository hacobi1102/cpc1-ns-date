"""
core/logger.py - Cấu hình logging chuẩn hóa, hỗ trợ UTF-8 cho console Windows và ghi log ra file.
"""

import logging
import os
import sys
from pathlib import Path

# Đảm bảo console Windows hỗ trợ UTF-8 chuẩn
if sys.platform.startswith("win"):
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        ctypes.windll.kernel32.SetConsoleCP(65001)
    except Exception:
        pass
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    os.environ["PYTHONUTF8"] = "1"
    os.environ["PYTHONIOENCODING"] = "utf-8"


def setup_logger(
    name: str = "CPC1",
    level: int = logging.INFO,
    log_file: Path | str | None = None
) -> logging.Logger:
    """
    Thiết lập và trả về Logger với định dạng chuẩn.

    Args:
        name: Tên logger (thường là __name__ hoặc tên module).
        level: Cấp độ log (mặc định logging.INFO).
        log_file: Đường dẫn file log tùy chọn.

    Returns:
        logging.Logger: Đối tượng logger đã cấu hình.
    """
    logger = logging.getLogger(name)
    logger.setLevel(level)

    # Tránh gắn handler lặp lại nhiều lần
    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] [%(name)s]: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # Console handler với UTF-8 stream
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # File handler nếu có
    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(str(log_path), encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger


def get_logger(name: str) -> logging.Logger:
    """Lấy logger nhanh cho module."""
    return logging.getLogger(name)
