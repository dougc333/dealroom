"""OpenArchClient.ping, the /health probe: reads the root folder's record,
which needs a valid login."""

import httpx2
import pytest

from contract_graphrag.openarch.client import OpenArchClient
from contract_graphrag.openarch.exceptions import OpenArchError


def client(status: int, seen: list) -> OpenArchClient:
    http = httpx2.Client(
        transport=httpx2.MockTransport(
            lambda request: (seen.append(request), httpx2.Response(status, json={"sys_id": "root"}))[1]
        ),
    )
    return OpenArchClient("http://openarch.test", "user", "password", http=http)


def test_ping_reads_the_root_folder():
    seen = []
    client(200, seen).ping()
    assert seen[0].url.path == "/api/documents/path/"


def test_ping_fails_on_a_bad_login():
    with pytest.raises(OpenArchError, match="401"):
        client(401, []).ping()


def test_each_request_carries_the_address_login_and_repository():
    # With one shared HTTP client, these go with each request, not on the client.
    seen: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json={})

    oa = OpenArchClient(
        "http://openarch.test/", "user", "password", http=httpx2.Client(transport=httpx2.MockTransport(answer))
    )
    oa.ping()
    [request] = seen
    assert str(request.url) == "http://openarch.test/api/documents/path/"
    assert request.headers["HXCS-REPOSITORY"] == "default"
    assert request.headers["Authorization"].startswith("Basic ")
