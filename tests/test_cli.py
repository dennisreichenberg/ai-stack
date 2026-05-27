import httpx
import pytest
from click.testing import CliRunner

from ai_stack import health, process
from ai_stack.cli import cli


@pytest.fixture
def runner():
    return CliRunner()


@pytest.fixture(autouse=True)
def patch_seams(monkeypatch):
    running: set[int] = set()
    counter = {"n": 2000}

    def spawn(command, *, cwd, env, log_path):
        counter["n"] += 1
        running.add(counter["n"])
        return counter["n"]

    def terminate(pid, timeout=10.0):
        running.discard(pid)
        return True

    monkeypatch.setattr(process, "spawn", spawn)
    monkeypatch.setattr(process, "pid_running", lambda pid: pid in running)
    monkeypatch.setattr(process, "terminate", terminate)
    monkeypatch.setattr(health, "tcp_port_open", lambda host, port, timeout: False)
    monkeypatch.setattr(
        health,
        "make_client",
        lambda timeout: httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200))),
    )
    return running


_DEFAULT_BODY = "  - {name: alpha, command: run-alpha}\n  - {name: beta, command: run-beta}\n"


def _cfg(tmp_path, body=_DEFAULT_BODY):
    p = tmp_path / "stack.yaml"
    p.write_text(f"state_dir: {tmp_path / 'state'}\nservices:\n{body}", encoding="utf-8")
    return ["--config", str(p)]


def test_status_runs_and_lists_services(runner, tmp_path):
    result = runner.invoke(cli, ["--config", _cfg(tmp_path)[1], "status"])
    assert result.exit_code == 0, result.output
    assert "alpha" in result.output and "beta" in result.output


def test_up_starts_services(runner, tmp_path):
    args = _cfg(tmp_path)
    result = runner.invoke(cli, [*args, "up"])
    assert result.exit_code == 0, result.output
    assert "started" in result.output


def test_up_single_service(runner, tmp_path):
    args = _cfg(tmp_path)
    result = runner.invoke(cli, [*args, "up", "alpha"])
    assert result.exit_code == 0, result.output
    assert "alpha" in result.output


def test_unknown_service_exits_2(runner, tmp_path):
    args = _cfg(tmp_path)
    result = runner.invoke(cli, [*args, "status", "ghost"])
    assert result.exit_code == 2
    assert "Unknown service" in result.output


def test_down_unmanaged_is_ok(runner, tmp_path):
    args = _cfg(tmp_path)
    result = runner.invoke(cli, [*args, "down"])
    assert result.exit_code == 0, result.output
    assert "not managed" in result.output


def test_up_failure_exits_1(runner, tmp_path, monkeypatch):
    def boom(command, *, cwd, env, log_path):
        raise OSError("no such binary")

    monkeypatch.setattr(process, "spawn", boom)
    args = _cfg(tmp_path)
    result = runner.invoke(cli, [*args, "up"])
    assert result.exit_code == 1
    assert "FAILED" in result.output


def test_logs_reports_tail(runner, tmp_path):
    args = _cfg(tmp_path)
    # Start so the state dir exists, then write a fake log.
    runner.invoke(cli, [*args, "up", "alpha"])
    log = tmp_path / "state" / "logs" / "alpha.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("hello-from-alpha\n", encoding="utf-8")
    result = runner.invoke(cli, [*args, "logs", "alpha"])
    assert result.exit_code == 0, result.output
    assert "hello-from-alpha" in result.output


def test_config_error_exits_2(runner, tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("services: 5\n", encoding="utf-8")
    result = runner.invoke(cli, ["--config", str(bad), "status"])
    assert result.exit_code == 2
    assert "Config error" in result.output
