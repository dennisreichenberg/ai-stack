"""Cross-platform process primitives used by the supervisor.

These three functions are the only place ai-stack touches real OS processes,
so the supervisor and CLI stay unit-testable: tests monkeypatch ``spawn``,
``pid_running`` and ``terminate`` and never start a real subprocess.

psutil gives us portable liveness checks and recursive child termination on
both Windows and POSIX.
"""

from __future__ import annotations

import os
import shlex
import subprocess
from collections.abc import Mapping
from pathlib import Path

import psutil

_IS_WINDOWS = os.name == "nt"


def split_command(command: str) -> list[str]:
    """Split a command string into argv, honouring the host platform quoting."""
    return shlex.split(command, posix=not _IS_WINDOWS)


def spawn(
    command: str,
    *,
    cwd: str | None,
    env: Mapping[str, str] | None,
    log_path: Path,
) -> int:
    """Start ``command`` detached, redirecting output to ``log_path``.

    Returns the new process id. The child is placed in its own process group /
    session so it survives the ai-stack invocation and can be stopped as a tree.
    """
    log_path.parent.mkdir(parents=True, exist_ok=True)
    argv = split_command(command)

    full_env = None
    if env:
        full_env = {**os.environ, **env}

    kwargs: dict = {}
    if _IS_WINDOWS:
        kwargs["creationflags"] = (
            subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        )
    else:
        kwargs["start_new_session"] = True

    log_handle = open(log_path, "ab", buffering=0)
    try:
        proc = subprocess.Popen(
            argv,
            cwd=cwd,
            env=full_env,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            **kwargs,
        )
    finally:
        log_handle.close()
    return proc.pid


def pid_running(pid: int) -> bool:
    """Return True if ``pid`` refers to a live (non-zombie) process."""
    if not psutil.pid_exists(pid):
        return False
    try:
        proc = psutil.Process(pid)
        return proc.status() != psutil.STATUS_ZOMBIE
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return False


def terminate(pid: int, timeout: float = 10.0) -> bool:
    """Stop the process tree rooted at ``pid``.

    Tries a graceful terminate first, then kills whatever is left after
    ``timeout`` seconds. Returns True if everything is gone afterwards.
    """
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return True

    procs = parent.children(recursive=True)
    procs.append(parent)

    for p in procs:
        try:
            p.terminate()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    gone, alive = psutil.wait_procs(procs, timeout=timeout)
    for p in alive:
        try:
            p.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    psutil.wait_procs(alive, timeout=timeout)
    return not pid_running(pid)
