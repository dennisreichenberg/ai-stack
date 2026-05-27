"""Click entry point for ai-stack.

Lifecycle commands (up / down / restart) render an action table and exit
non-zero if any step failed -- cron/CI friendly. ``status`` prints the
per-service table; ``logs`` tails a service log.
"""

from __future__ import annotations

import sys
from pathlib import Path

import click
from rich.console import Console

from . import __version__, reporter
from . import config as config_mod
from .supervisor import Supervisor

console = Console()


def _load(config_path: Path | None) -> config_mod.Config:
    try:
        return config_mod.load_config(config_path)
    except config_mod.ConfigError as exc:
        console.print(f"[red]Config error:[/red] {exc}")
        sys.exit(2)


def _supervisor(ctx: click.Context) -> Supervisor:
    return Supervisor(_load(ctx.obj.get("config_path")))


def _select(ctx: click.Context, services: tuple[str, ...]) -> tuple[str, ...] | None:
    """Validate requested service names against the config; None means all."""
    if not services:
        return None
    cfg = _load(ctx.obj.get("config_path"))
    known = {s.name for s in cfg.services}
    unknown = [s for s in services if s not in known]
    if unknown:
        console.print(
            f"[red]Unknown service(s):[/red] {', '.join(unknown)} "
            f"(known: {', '.join(sorted(known))})"
        )
        sys.exit(2)
    return services


def _emit(title: str, results) -> None:
    reporter.print_action_table(console, title, results)
    if any(not r.ok for r in results):
        sys.exit(1)


@click.group()
@click.version_option(__version__, package_name="ai-stack")
@click.option(
    "--config",
    "config_path",
    type=click.Path(dir_okay=False, path_type=Path),
    default=None,
    help="Path to a stack config YAML (default: ~/.ai-stack/config.yaml, "
    "else the bundled default).",
)
@click.pass_context
def cli(ctx: click.Context, config_path: Path | None) -> None:
    """Lifecycle supervisor for the local AI stack (Ollama, vLLM, proxy, n8n)."""
    ctx.ensure_object(dict)
    ctx.obj["config_path"] = config_path


@cli.command("up")
@click.argument("services", nargs=-1)
@click.pass_context
def up_cmd(ctx: click.Context, services: tuple[str, ...]) -> None:
    """Start the stack (or the named SERVICES) in start order."""
    names = _select(ctx, services)
    _emit("Starting services", _supervisor(ctx).up(names))


@cli.command("down")
@click.argument("services", nargs=-1)
@click.pass_context
def down_cmd(ctx: click.Context, services: tuple[str, ...]) -> None:
    """Stop the stack (or the named SERVICES) in reverse order."""
    names = _select(ctx, services)
    _emit("Stopping services", _supervisor(ctx).down(names))


@cli.command("restart")
@click.argument("services", nargs=-1)
@click.pass_context
def restart_cmd(ctx: click.Context, services: tuple[str, ...]) -> None:
    """Restart the stack (or the named SERVICES): down then up."""
    names = _select(ctx, services)
    _emit("Restarting services", _supervisor(ctx).restart(names))


@cli.command("status")
@click.argument("services", nargs=-1)
@click.pass_context
def status_cmd(ctx: click.Context, services: tuple[str, ...]) -> None:
    """Show per-service process state, port reachability and a health ping."""
    names = _select(ctx, services)
    statuses = _supervisor(ctx).status(names)
    reporter.print_status_table(console, statuses)


@cli.command("logs")
@click.argument("service")
@click.option("--lines", "-n", type=int, default=40, show_default=True, help="Tail N lines.")
@click.pass_context
def logs_cmd(ctx: click.Context, service: str, lines: int) -> None:
    """Print the tail of a managed SERVICE's log file."""
    names = _select(ctx, (service,))
    sup = _supervisor(ctx)
    out = sup.tail_log(service, lines)
    path = sup.logfile(service)
    if not out:
        console.print(f"[dim]No log output yet at {path}[/dim]")
        return
    console.print(f"[dim]== {path} (last {len(out)} line(s)) ==[/dim]")
    for line in out:
        console.print(line, highlight=False, markup=False)
    _ = names  # validated above


def main() -> None:
    cli()


if __name__ == "__main__":  # pragma: no cover
    main()
