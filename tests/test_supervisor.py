import httpx
import pytest

from ai_stack import health, process
from ai_stack.config import Config, ServiceSpec
from ai_stack.supervisor import (
    RUN_DISABLED,
    RUN_EXTERNAL,
    RUN_RUNNING,
    RUN_STOPPED,
    Supervisor,
)


class FakeProcess:
    """In-memory stand-in for the real OS process seams."""

    def __init__(self):
        self.running: set[int] = set()
        self.spawned: list[str] = []
        self.terminated: list[int] = []
        self._next = 1000

    def spawn(self, command, *, cwd, env, log_path):
        self.spawned.append(command)
        self._next += 1
        self.running.add(self._next)
        return self._next

    def pid_running(self, pid):
        return pid in self.running

    def terminate(self, pid, timeout=10.0):
        self.running.discard(pid)
        self.terminated.append(pid)
        return True


@pytest.fixture
def env(tmp_path, monkeypatch):
    fake = FakeProcess()
    monkeypatch.setattr(process, "spawn", fake.spawn)
    monkeypatch.setattr(process, "pid_running", fake.pid_running)
    monkeypatch.setattr(process, "terminate", fake.terminate)
    # Default: nothing is listening, and any health ping "succeeds" via a mock.
    monkeypatch.setattr(health, "tcp_port_open", lambda host, port, timeout: False)
    monkeypatch.setattr(
        health,
        "make_client",
        lambda timeout: httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200))),
    )

    def make(services):
        return Supervisor(Config(services=tuple(services), state_dir=tmp_path, timeout=1.0))

    return fake, make, monkeypatch


def test_start_writes_pidfile_and_reports_started(env):
    fake, make, _ = env
    sup = make([ServiceSpec(name="a", command="run-a")])  # no port/health -> ready at once
    res = sup.start_service(sup.cfg.services[0])
    assert res.ok and "started" in res.detail
    assert fake.spawned == ["run-a"]
    pid = sup.running_pid(sup.cfg.services[0])
    assert pid is not None and sup.pidfile("a").exists()


def test_start_is_idempotent_when_running(env):
    fake, make, _ = env
    sup = make([ServiceSpec(name="a", command="run-a")])
    sup.start_service(sup.cfg.services[0], wait=False)
    res = sup.start_service(sup.cfg.services[0], wait=False)
    assert res.ok and "already running" in res.detail
    assert len(fake.spawned) == 1  # not spawned twice


def test_start_skips_when_port_in_use_externally(env):
    fake, make, monkeypatch = env
    monkeypatch.setattr(health, "tcp_port_open", lambda host, port, timeout: True)
    sup = make([ServiceSpec(name="a", command="run-a", port=4117)])
    res = sup.start_service(sup.cfg.services[0], wait=False)
    assert res.ok and "external" in res.detail
    assert fake.spawned == []


def test_start_skips_disabled(env):
    _, make, _ = env
    sup = make([ServiceSpec(name="a", command="run-a", enabled=False)])
    res = sup.start_service(sup.cfg.services[0])
    assert res.ok and "disabled" in res.detail


def test_stop_terminates_and_clears_pidfile(env):
    fake, make, _ = env
    sup = make([ServiceSpec(name="a", command="run-a")])
    svc = sup.cfg.services[0]
    sup.start_service(svc, wait=False)
    pid = sup.running_pid(svc)
    res = sup.stop_service(svc)
    assert res.ok and "stopped" in res.detail
    assert pid in fake.terminated
    assert not sup.pidfile("a").exists()


def test_stop_unmanaged_service(env):
    _, make, _ = env
    sup = make([ServiceSpec(name="a", command="run-a")])
    res = sup.stop_service(sup.cfg.services[0])
    assert res.ok and "not managed" in res.detail


def test_stale_pidfile_is_cleared_on_running_pid(env):
    fake, make, _ = env
    sup = make([ServiceSpec(name="a", command="run-a")])
    sup._write_pidfile("a", 999999)  # never in fake.running
    assert sup.running_pid(sup.cfg.services[0]) is None
    assert not sup.pidfile("a").exists()


def test_status_states(env):
    fake, make, monkeypatch = env
    sup = make(
        [
            ServiceSpec(name="run", command="c"),
            ServiceSpec(name="stop", command="c", port=2222),
            ServiceSpec(name="off", command="c", enabled=False),
        ]
    )
    sup.start_service(sup.cfg.find("run"), wait=False)

    statuses = {s.name: s for s in sup.status()}
    assert statuses["run"].run_state == RUN_RUNNING
    assert statuses["run"].pid is not None
    assert statuses["stop"].run_state == RUN_STOPPED
    assert statuses["off"].run_state == RUN_DISABLED


def test_status_external(env):
    fake, make, monkeypatch = env
    monkeypatch.setattr(health, "tcp_port_open", lambda host, port, timeout: True)
    sup = make([ServiceSpec(name="x", command="c", port=5678)])
    (status,) = sup.status()
    assert status.run_state == RUN_EXTERNAL
    assert status.pid is None


def test_up_down_restart_order(env):
    fake, make, _ = env
    services = [ServiceSpec(name=n, command="c") for n in ("a", "b", "c")]
    sup = make(services)

    up = sup.up()
    assert [r.name for r in up] == ["a", "b", "c"]

    down = sup.down()
    assert [r.name for r in down] == ["c", "b", "a"]

    restart = sup.restart()
    assert [r.name for r in restart] == ["c", "b", "a", "a", "b", "c"]


def test_select_unknown_service_raises(env):
    _, make, _ = env
    sup = make([ServiceSpec(name="a", command="c")])
    with pytest.raises(KeyError):
        sup.up(("nope",))


def test_tail_log_reads_recent_lines(env):
    _, make, _ = env
    sup = make([ServiceSpec(name="a", command="c")])
    log = sup.logfile("a")
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("l1\nl2\nl3\nl4\n", encoding="utf-8")
    assert sup.tail_log("a", 2) == ["l3", "l4"]
    assert sup.tail_log("missing", 5) == []


def test_wait_until_ready_no_port_no_health_is_immediate(env):
    _, make, _ = env
    sup = make([ServiceSpec(name="a", command="c")])
    assert sup.wait_until_ready(sup.cfg.services[0]) is True
