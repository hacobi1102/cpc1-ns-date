"""Validate in a private staging file, then replace atomically."""
from pathlib import Path
import os
import shutil
import tempfile
import threading
import uuid
import time
from core.config import ensure_data_dir, load_settings, iter_data_files
from services.data_service import DataService, MAX_FILE_BYTES
from core.exceptions import DataProcessingError

_publish_lock = threading.RLock()

def publish_inventory(source: Path, original_name: str, *, replace_original=False):
    source = Path(source)
    ext = Path(original_name).suffix.lower()
    if ext not in (".xlsx", ".xls") or source.stat().st_size == 0 or source.stat().st_size > MAX_FILE_BYTES:
        raise DataProcessingError("File Excel không hợp lệ hoặc vượt quá 25 MB.")
    safe_name = "".join(c for c in Path(original_name).name if c.isalnum() or c in " .-_")
    safe_name = safe_name.lstrip(" .")[:140].rstrip(" .")
    if not safe_name.lower().endswith(ext):
        safe_name += ext
    directory = ensure_data_dir()
    with _publish_lock:
        fd, temporary = tempfile.mkstemp(dir=directory, prefix=".incoming-", suffix=ext)
        os.close(fd)
        temporary = Path(temporary)
        try:
            with source.open("rb") as src, temporary.open("wb") as dest:
                shutil.copyfileobj(src, dest)
                dest.flush()
                os.fsync(dest.fileno())
            df = DataService.load_data(temporary, load_settings()["thresholds"])
            target = directory / (safe_name if replace_original else f"Bao_cao_ton_kho_{uuid.uuid4().hex[:12]}_{safe_name}")
            # Never allow client-provided time to select an older/different report.
            now = time.time_ns()
            newest = now
            for old in iter_data_files():
                try: newest = max(newest,old.stat().st_mtime_ns + 1000)
                except OSError: pass
            os.utime(temporary, ns=(now,newest))
            os.replace(temporary, target)
            return target, len(df)
        finally:
            temporary.unlink(missing_ok=True)
