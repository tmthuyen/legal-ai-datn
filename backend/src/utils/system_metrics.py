"""Tiện ích đọc thông số CPU, RAM và uptime của hệ thống."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from src.utils.logger import setup_logger

logger = setup_logger("system_metrics", "system_metrics.log")


@dataclass(frozen=True)
class SystemMetrics:
    """Thông số tài nguyên hệ thống dùng cho endpoint health."""

    cpu_percent: float | None = None
    ram_used_mb: float | None = None
    ram_total_mb: float | None = None
    ram_percent: float | None = None
    uptime_seconds: float | None = None


def get_system_metrics() -> SystemMetrics:
    """Lấy thông số CPU, RAM và uptime hiện tại.

    Returns:
        SystemMetrics: Thông số hệ thống; các trường là None nếu không đo được.
    """
    try:
        import psutil  # type: ignore[import-not-found]
    except Exception:
        logger.warning("Không thể import psutil để đọc thông số hệ thống")
        return SystemMetrics()

    try:
        memory: Any = psutil.virtual_memory()
        boot_time = float(psutil.boot_time())
        uptime = max(0.0, time.time() - boot_time)
        used_mb = float(memory.used) / (1024 * 1024)
        total_mb = float(memory.total) / (1024 * 1024)
        return SystemMetrics(
            cpu_percent=round(float(psutil.cpu_percent(interval=None)), 2),
            ram_used_mb=round(used_mb, 2),
            ram_total_mb=round(total_mb, 2),
            ram_percent=round(float(memory.percent), 2),
            uptime_seconds=round(uptime, 2),
        )
    except Exception:
        logger.exception("Lỗi khi đọc thông số CPU/RAM hệ thống")
        return SystemMetrics()
