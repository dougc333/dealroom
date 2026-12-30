"""GET /: the web page that asks through POST /ask (phase 14)."""

from api_fakes import client


def test_the_page_is_served_at_the_root():
    response = client().get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "<form" in response.text


def test_the_page_asks_through_the_api():
    page = client().get("/").text
    assert 'fetch("/ask"' in page


def test_the_page_never_writes_markup_from_the_answer():
    # Decision D3: answers and quotes come from a model and from contracts;
    # textContent shows them as text, innerHTML would run a tag inside them.
    page = client().get("/").text
    assert "innerHTML" not in page
    assert "outerHTML" not in page
    assert "insertAdjacentHTML" not in page


def test_the_page_is_not_part_of_the_api_schema():
    paths = client().get("/openapi.json").json()["paths"]
    assert "/" not in paths
