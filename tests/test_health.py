import httpx

from ai_stack import health
from ai_stack.health import STATUS_DOWN, STATUS_NA, STATUS_UP


def test_probe_port_open(monkeypatch):
    monkeypatch.setattr(health, "tcp_port_open", lambda host, port, timeout: True)
    res = health.probe_port("127.0.0.1", 1234, 1.0)
    assert res.status == STATUS_UP


def test_probe_port_closed(monkeypatch):
    monkeypatch.setattr(health, "tcp_port_open", lambda host, port, timeout: False)
    res = health.probe_port("127.0.0.1", 1234, 1.0)
    assert res.status == STATUS_DOWN


def test_probe_port_none_is_na():
    assert health.probe_port("127.0.0.1", None, 1.0).status == STATUS_NA


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_probe_health_up():
    client = _client(lambda req: httpx.Response(200, json={"ok": True}))
    assert health.probe_health(client, "http://x/healthz").status == STATUS_UP


def test_probe_health_http_error_is_down():
    client = _client(lambda req: httpx.Response(503))
    res = health.probe_health(client, "http://x/healthz")
    assert res.status == STATUS_DOWN
    assert "503" in res.detail


def test_probe_health_connect_error_is_down():
    def handler(req):
        raise httpx.ConnectError("refused", request=req)

    res = health.probe_health(_client(handler), "http://x/healthz")
    assert res.status == STATUS_DOWN
    assert res.detail == "connection refused"


def test_probe_health_none_is_na():
    client = _client(lambda req: httpx.Response(200))
    assert health.probe_health(client, None).status == STATUS_NA
