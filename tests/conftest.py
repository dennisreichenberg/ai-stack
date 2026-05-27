"""Shared test fixtures.

Every health probe is exercised through an ``httpx.MockTransport`` and every
process operation through monkeypatched seams, so no real upstream, socket or
subprocess is ever contacted.
"""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

Handler = Callable[[httpx.Request], httpx.Response]


def routed(routes: dict[str, httpx.Response]) -> Handler:
    """Build a handler mapping a request path to a canned response."""

    def handler(request: httpx.Request) -> httpx.Response:
        return routes.get(request.url.path, httpx.Response(404))

    return handler


@pytest.fixture
def mock_client() -> Callable[[Handler], httpx.Client]:
    """Factory: build an ``httpx.Client`` backed by a ``MockTransport`` handler."""

    def _factory(handler: Handler) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(handler))

    return _factory
