"""GET /health: one check per service."""

from api_fakes import client, ok
from neo4j.exceptions import ServiceUnavailable


def test_health_ok():
    response = client().get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "neo4j": "ok", "openarch": "ok", "postgres": "ok"}


def test_health_names_the_service_that_is_down():
    def down():
        raise ServiceUnavailable("Unable to connect")

    response = client(neo4j=down, openarch=ok, postgres=ok).get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "down", "neo4j": "down", "openarch": "ok", "postgres": "ok"}
