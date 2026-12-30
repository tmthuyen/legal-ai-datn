# -*- coding: utf-8 -*-
"""Unit tests cho health CPU/RAM."""

from types import SimpleNamespace

from src.utils.system_metrics import SystemMetrics, get_system_metrics


def test_get_system_metrics_returns_none_on_import_error(monkeypatch):
    """Thiếu psutil thì utility trả metrics rỗng, không ném lỗi."""
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "psutil":
            raise ImportError("psutil not installed")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)

    metrics = get_system_metrics()

    assert metrics == SystemMetrics()


def test_health_route_includes_system_metrics(monkeypatch):
    """Endpoint /health trả thêm các field CPU/RAM/uptime."""
    from src.api.routes import health as health_module

    monkeypatch.setattr(
        health_module,
        "get_system_metrics",
        lambda: SystemMetrics(
            cpu_percent=12.5,
            ram_used_mb=1024.0,
            ram_total_mb=4096.0,
            ram_percent=25.0,
            uptime_seconds=3600.0,
        ),
    )
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(services=None))
    )

    response = health_module.health(request)
    data = response.result

    assert data.cpu_percent == 12.5
    assert data.ram_used_mb == 1024.0
    assert data.ram_total_mb == 4096.0
    assert data.ram_percent == 25.0
    assert data.uptime_seconds == 3600.0
