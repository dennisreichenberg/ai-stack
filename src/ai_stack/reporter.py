"""Rich renderers for ai-stack output."""

from __future__ import annotations

from rich.console import Console
from rich.table import Table

from .health import STATUS_DOWN, STATUS_NA, STATUS_UP, ProbeResult
from .supervisor import (
    RUN_DISABLED,
    RUN_EXTERNAL,
    RUN_RUNNING,
    RUN_STOPPED,
    ActionResult,
    ServiceStatus,
)

_PROBE_CELL = {
    STATUS_UP: "[green]up[/green]",
    STATUS_DOWN: "[red]down[/red]",
    STATUS_NA: "[dim]n/a[/dim]",
}

_RUN_CELL = {
    RUN_RUNNING: "[green]running[/green]",
    RUN_STOPPED: "[red]stopped[/red]",
    RUN_EXTERNAL: "[yellow]external[/yellow]",
    RUN_DISABLED: "[dim]disabled[/dim]",
}


def _probe(p: ProbeResult) -> str:
    return f"{_PROBE_CELL.get(p.status, p.status)} [dim]{p.detail}[/dim]"


def print_status_table(console: Console, statuses: list[ServiceStatus]) -> None:
    table = Table(title="AI stack status")
    table.add_column("Service", style="cyan")
    table.add_column("Process")
    table.add_column("PID", justify="right")
    table.add_column("Port")
    table.add_column("Health")
    for s in statuses:
        table.add_row(
            s.name,
            _RUN_CELL.get(s.run_state, s.run_state),
            str(s.pid) if s.pid is not None else "-",
            _probe(s.port),
            _probe(s.health),
        )
    console.print(table)


def print_action_table(console: Console, title: str, results: list[ActionResult]) -> None:
    table = Table(title=title)
    table.add_column("Service", style="cyan")
    table.add_column("Result")
    table.add_column("Detail")
    for r in results:
        mark = "[green]ok[/green]" if r.ok else "[red]FAILED[/red]"
        table.add_row(r.name, mark, r.detail)
    console.print(table)
