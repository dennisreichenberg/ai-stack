"""Lifecycle orchestration: start, stop, restart and status of the stack.

The supervisor tracks the processes it starts via pidfiles and per-service log
files under the configured state directory (default ``~/.ai-stack``). It only
stops what it started (services with a live pidfile); a port that is already in
use by an externally-started process is reported as ``external`` and left
alone.

All OS-process work goes through :mod:`ai_stack.process` and all probes through
:mod:`ai_stack.health`, both of which expose seams the tests monkeypatch -- so
the supervisor itself is exercised without real subprocesses or sockets.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from . import health, process
from .config import Config, ServiceSpec

# Process lifecycle states reported by status.
RUN_RUNNING = "running"  # managed by ai-stack (live pidfile)
RUN_STOPPED = "stopped"  # enabled but not running
RUN_EXTERNAL = "external"  # port in use, but not started by ai-stack
RUN_DISABLED = "disabled"  # enabled: false in config

_POLL_INTERVAL = 0.5


@dataclass(frozen=True)
class ServiceStatus:
    name: str
    run_state: str
    pid: int | None
    port: health.ProbeResult
    health: health.ProbeResult


@dataclass(frozen=True)
class ActionResult:
    name: str
    ok: bool
    detail: str


class Supervisor:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg

    # -- state files -----------------------------------------------------
    def pidfile(self, name: str) -> Path:
        return self.cfg.state_dir / "run" / f"{name}.pid"

    def logfile(self, name: str) -> Path:
        return self.cfg.state_dir / "logs" / f"{name}.log"

    def _read_pidfile(self, name: str) -> int | None:
        path = self.pidfile(name)
        if not path.exists():
            return None
        try:
            return int(path.read_text(encoding="utf-8").strip())
        except (ValueError, OSError):
            return None

    def _write_pidfile(self, name: str, pid: int) -> None:
        path = self.pidfile(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(pid), encoding="utf-8")

    def _clear_pidfile(self, name: str) -> None:
        self.pidfile(name).unlink(missing_ok=True)

    def running_pid(self, svc: ServiceSpec) -> int | None:
        """Return the live managed pid for ``svc``, clearing a stale pidfile."""
        pid = self._read_pidfile(svc.name)
        if pid is None:
            return None
        if process.pid_running(pid):
            return pid
        self._clear_pidfile(svc.name)
        return None

    # -- lifecycle -------------------------------------------------------
    def start_service(self, svc: ServiceSpec, *, wait: bool = True) -> ActionResult:
        if not svc.enabled:
            return ActionResult(svc.name, True, "disabled (skipped)")

        pid = self.running_pid(svc)
        if pid is not None:
            return ActionResult(svc.name, True, f"already running (pid {pid})")

        if svc.port is not None and health.tcp_port_open(svc.host, svc.port, self.cfg.timeout):
            return ActionResult(
                svc.name, True, f"port {svc.port} already in use (external); not started"
            )

        try:
            pid = process.spawn(
                svc.command,
                cwd=svc.cwd,
                env=svc.env,
                log_path=self.logfile(svc.name),
            )
        except Exception as exc:  # noqa: BLE001 - surface spawn failure as a result
            return ActionResult(svc.name, False, f"spawn failed: {exc}")

        self._write_pidfile(svc.name, pid)

        if wait and self.wait_until_ready(svc):
            return ActionResult(svc.name, True, f"started (pid {pid}, ready)")
        if wait:
            return ActionResult(
                svc.name, True, f"started (pid {pid}, not yet responding -- check logs)"
            )
        return ActionResult(svc.name, True, f"started (pid {pid})")

    def stop_service(self, svc: ServiceSpec) -> ActionResult:
        pid = self._read_pidfile(svc.name)
        if pid is None:
            return ActionResult(svc.name, True, "not managed by ai-stack (no pidfile)")
        if not process.pid_running(pid):
            self._clear_pidfile(svc.name)
            return ActionResult(svc.name, True, "already stopped (stale pidfile cleared)")
        ok = process.terminate(pid, self.cfg.timeout)
        if ok:
            self._clear_pidfile(svc.name)
            return ActionResult(svc.name, True, f"stopped (pid {pid})")
        return ActionResult(svc.name, False, f"failed to stop (pid {pid})")

    def wait_until_ready(self, svc: ServiceSpec) -> bool:
        """Poll port/health until ready or ``svc.start_timeout`` elapses.

        Returns True once ready. If the service defines neither a port nor a
        health_url there is nothing to wait on, so it returns True immediately.
        """
        if svc.port is None and not svc.health_url:
            return True
        deadline = time.monotonic() + svc.start_timeout
        client = health.make_client(self.cfg.timeout)
        try:
            while True:
                if self._is_ready(svc, client):
                    return True
                if time.monotonic() >= deadline:
                    return False
                time.sleep(_POLL_INTERVAL)
        finally:
            client.close()

    def _is_ready(self, svc: ServiceSpec, client) -> bool:
        if svc.health_url:
            return health.probe_health(client, svc.health_url).status == health.STATUS_UP
        return health.tcp_port_open(svc.host, svc.port, self.cfg.timeout)

    def status_service(self, svc: ServiceSpec, client) -> ServiceStatus:
        port = health.probe_port(svc.host, svc.port, self.cfg.timeout)
        hp = health.probe_health(client, svc.health_url)
        pid = self.running_pid(svc)

        if not svc.enabled:
            run_state = RUN_DISABLED
        elif pid is not None:
            run_state = RUN_RUNNING
        elif port.status == health.STATUS_UP:
            run_state = RUN_EXTERNAL
        else:
            run_state = RUN_STOPPED
        return ServiceStatus(svc.name, run_state, pid, port, hp)

    # -- batch operations over (optionally filtered) services ------------
    def _select(self, names: tuple[str, ...] | None) -> list[ServiceSpec]:
        if not names:
            return list(self.cfg.services)
        selected = []
        for n in names:
            svc = self.cfg.find(n)
            if svc is None:
                raise KeyError(n)
            selected.append(svc)
        return selected

    def up(self, names: tuple[str, ...] | None = None) -> list[ActionResult]:
        return [self.start_service(s) for s in self._select(names)]

    def down(self, names: tuple[str, ...] | None = None) -> list[ActionResult]:
        return [self.stop_service(s) for s in reversed(self._select(names))]

    def restart(self, names: tuple[str, ...] | None = None) -> list[ActionResult]:
        results = self.down(names)
        results.extend(self.up(names))
        return results

    def status(self, names: tuple[str, ...] | None = None) -> list[ServiceStatus]:
        client = health.make_client(self.cfg.timeout)
        try:
            return [self.status_service(s, client) for s in self._select(names)]
        finally:
            client.close()

    def tail_log(self, name: str, lines: int) -> list[str]:
        path = self.logfile(name)
        if not path.exists():
            return []
        content = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return content[-lines:]
