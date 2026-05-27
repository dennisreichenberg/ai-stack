"""Lightweight reachability + health probes for managed services.

This mirrors the probe convention established by ai-doctor (a ``ProbeResult``
dataclass, a ``make_client`` seam tests monkeypatch, and short error strings)
rather than duplicating ai-doctor's full diagnostic report. ai-stack only needs
a quick "is the port open / does the health endpoint answer" signal to drive
lifecycle decisions and the status table; deep diagnosis stays in ai-doctor.

Probes never raise: any failure is reported as ``down`` with a short detail.
"""

from __future__ import annotations

import socket
from dataclasses import dataclass

import httpx

STATUS_UP = "up"
STATUS_DOWN = "down"
STATUS_NA = "n/a"


@dataclass(frozen=True)
class ProbeResult:
    status: str  # one of STATUS_UP / STATUS_DOWN / STATUS_NA
    detail: str


def make_client(timeout: float) -> httpx.Client:
    """Build the HTTP client used for health probes (monkeypatched in tests)."""
    return httpx.Client(timeout=timeout)


def _short_error(exc: Exception) -> str:
    if isinstance(exc, httpx.ConnectError):
        return "connection refused"
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    return type(exc).__name__


def tcp_port_open(host: str, port: int, timeout: float) -> bool:
    """Return True if a TCP connection to ``host:port`` succeeds.

    Isolated in its own function so tests can monkeypatch it without opening
    real sockets.
    """
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def probe_port(host: str, port: int | None, timeout: float) -> ProbeResult:
    if port is None:
        return ProbeResult(STATUS_NA, "no port configured")
    if tcp_port_open(host, port, timeout):
        return ProbeResult(STATUS_UP, f"{host}:{port} open")
    return ProbeResult(STATUS_DOWN, f"{host}:{port} closed")


def probe_health(client: httpx.Client, health_url: str | None) -> ProbeResult:
    if not health_url:
        return ProbeResult(STATUS_NA, "no health_url configured")
    url = health_url.rstrip("/")
    try:
        resp = client.get(url)
        resp.raise_for_status()
        return ProbeResult(STATUS_UP, f"HTTP {resp.status_code}")
    except Exception as exc:  # noqa: BLE001 - probes must never raise
        return ProbeResult(STATUS_DOWN, _short_error(exc))
