"""GET /: the web page (phase 14), one static file inside this package so the
installed package, and the image, carry it."""

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

PAGE = Path(__file__).with_name("index.html")

router = APIRouter()


# Not in the OpenAPI schema: the page is not part of the API's contract.
@router.get("/", include_in_schema=False)
def page() -> FileResponse:
    return FileResponse(PAGE, media_type="text/html")
