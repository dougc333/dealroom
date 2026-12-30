"""A small client for the OpenArch REST API.

OpenArch stores the contracts (PDF), their chunks and vectors (Parquet), and
runs the vector search. Its records live in MongoDB and its search index in
OpenSearch, but our code only ever talks to the OpenArch API on port 8080;
OpenArch decides where each piece goes.

Every method is one or two HTTP calls, the same ones that can be tried by
hand in the Swagger page (http://localhost:8080/swagger-ui/index.html):

    get             GET    /api/documents/{id}
    find_child      GET    /api/documents/path/{parent path}/{name}   (404 = none)
    get_or_create   find_child, then POST /api/documents/{parent id}
    delete          DELETE /api/documents/{id}
    add_mixin       GET, then PATCH /api/documents/{id}               (JSON Patch)
    upload          POST   /api/upload?fileName=...&mimeType=...      (returns a receipt)
    set_file        PUT    /api/documents/{id}  {"sysfile_blob": {"uploadId": ...}}
    put_embeddings  POST   /api/documents/{parent id}  (new "_e_openai1024" child)
                    or PUT /api/documents/{child id}   (replace its Parquet)
    wait_for_indexing  GET /api/query/waitForFullTextSearchIndexing
    vector_search   POST   /api/query/embeddings

How one contract goes in: folder and SysFile record (MongoDB) -> upload the
PDF and attach it -> mixin SysHasEmbeddings -> upload the Parquet and attach
it to the "_e_openai1024" child -> OpenArch copies each chunk into the
OpenSearch index in the background -> wait_for_indexing -> vector_search.
"""

import hashlib
import json
import uuid
from pathlib import Path
from urllib.parse import quote

import httpx2

from contract_graphrag.openarch.config import OpenArchSettings
from contract_graphrag.openarch.constants import EMBEDDING_TYPE, EMBEDDINGS_DOC_NAME, MAX_NAME_LENGTH
from contract_graphrag.openarch.exceptions import OpenArchError


def document_name(name: str) -> str:
    """The name to give OpenArch: `name` itself if it fits, else a shorter one.

    A long name keeps its beginning (readable) and its extension, with 8
    characters of the full name's hash in between, so the result is the same
    on every run and two long names never end up the same.
    """
    if len(name) <= MAX_NAME_LENGTH:
        return name
    stem, dot, extension = name.rpartition(".")
    if not dot:  # no extension
        stem, extension = name, ""
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
    ending = f"-{digest}{dot}{extension}"
    return stem[: MAX_NAME_LENGTH - len(ending)] + ending


class OpenArchClient:
    """Holds the connection settings; each method is one API operation."""

    def __init__(
        self,
        base_url: str,
        user: str,
        password: str,
        *,
        http: httpx2.Client,
        repository: str = "default",
        timeout: float = 60.0,
    ):
        # `http` is the API's shared client (http_client.py), so the address,
        # the login (Basic auth) and the repository header go with each
        # request instead of being set on the client.
        self._http = http
        self._base_url = base_url.rstrip("/")
        self._auth = (user, password)
        self._headers = {"HXCS-REPOSITORY": repository}
        self._timeout = timeout

    @classmethod
    def from_settings(cls, settings: OpenArchSettings, http: httpx2.Client) -> "OpenArchClient":
        """Build a client from .env; the password is unmasked only here."""
        return cls(
            settings.openarch_url,
            settings.openarch_user,
            settings.openarch_password.get_secret_value(),
            http=http,
        )

    def _send(self, method: str, url: str, **kwargs) -> httpx2.Response:
        """Send one request to OpenArch with its address, login and header."""
        headers = {**self._headers, **kwargs.pop("headers", {})}
        return self._http.request(
            method, self._base_url + url, auth=self._auth, headers=headers, timeout=self._timeout, **kwargs
        )

    def _call(self, method: str, url: str, **kwargs) -> httpx2.Response:
        """Send one request; raise with OpenArch's own message on an error."""
        response = self._send(method, url, **kwargs)
        if response.status_code >= 400:
            raise OpenArchError(f"{method} {url} -> {response.status_code}: {response.text[:500]}")
        return response

    def ping(self) -> None:
        """Raise unless OpenArch answers: reads the root folder's record, which
        also checks the login. Used by the API's /health."""
        self._call("GET", "/api/documents/path/")

    # --- Documents (records in MongoDB) ------------------------------------

    def get(self, doc_id: str) -> dict:
        """Return a document's record (name, type, path, mixins, ...)."""
        return self._call("GET", f"/api/documents/{doc_id}").json()

    def find_child(self, parent_id: str, name: str) -> str | None:
        """Return the id of the child called `name`, or None if there is none.

        Looks the child up by its path (parent path + name). Unlike a search
        query, this reads the record directly, so a document created a moment
        ago is found at once.
        """
        parent_path = self.get(parent_id)["sys_path"].rstrip("/")
        # quote() encodes spaces, commas, parentheses... found in contract
        # names; safe="" also encodes "/", which would otherwise be read as
        # a deeper folder.
        response = self._send("GET", f"/api/documents/path{parent_path}/{quote(name, safe='')}")
        if response.status_code == 404:
            return None
        if response.status_code >= 400:
            raise OpenArchError(f"find_child {name!r} -> {response.status_code}: {response.text[:500]}")
        return response.json()["sys_id"]

    def get_or_create(self, parent_id: str, primary_type: str, name: str, title: str | None = None) -> str:
        """Return the id of the child `name`, creating it if it does not exist.

        Running ingestion twice must not duplicate folders or contracts.
        """
        if (existing := self.find_child(parent_id, name)) is not None:
            return existing
        body = {"sys_primaryType": primary_type, "sys_name": name}
        if title:
            body["sys_title"] = title
        return self._call("POST", f"/api/documents/{parent_id}", json=body).json()["sys_id"]

    def delete(self, doc_id: str) -> None:
        """Delete a document and everything under it (children, files, chunks)."""
        self._call("DELETE", f"/api/documents/{doc_id}")

    def add_mixin(self, doc_id: str, mixin: str) -> None:
        """Add a mixin (an extra capability) to a document; no-op if present.

        A JSON Patch "add" to the end of the list keeps the existing mixins.
        """
        if mixin in self.get(doc_id)["sys_mixinTypes"]:
            return
        patch = [{"op": "add", "path": "/sys_mixinTypes/-", "value": mixin}]
        self._call(
            "PATCH",
            f"/api/documents/{doc_id}",
            content=json.dumps(patch),
            headers={"Content-Type": "application/json-patch+json"},
        )

    # --- Files -------------------------------------------------------------

    def upload(self, path: Path, mime_type: str) -> str:
        """Send a file's bytes to OpenArch and return the upload id (a receipt).

        The file is not attached to anything yet: set_file or put_embeddings
        attach it to a document using this id.
        """
        response = self._call(
            "POST",
            "/api/upload",
            params={"fileName": path.name, "mimeType": mime_type},
            content=path.read_bytes(),
        )
        return response.json()["id"]

    def set_file(self, doc_id: str, upload_id: str) -> None:
        """Attach an uploaded file (the contract PDF) to a SysFile document."""
        self._call("PUT", f"/api/documents/{doc_id}", json={"sysfile_blob": {"uploadId": upload_id}})

    def put_embeddings(self, parent_id: str, upload_id: str) -> str:
        """Attach an uploaded Parquet of chunks + vectors to a contract.

        The Parquet lives in a child document of type SysEmbeddings named
        "_e_openai1024". If the child exists (a second run), only its file is
        replaced; otherwise it is created. Returns the child's id.
        The parent must already have the mixin SysHasEmbeddings.
        """
        file_ref = {"sysemb_embeddings": {"uploadId": upload_id}}
        if (child := self.find_child(parent_id, EMBEDDINGS_DOC_NAME)) is not None:
            self._call("PUT", f"/api/documents/{child}", json=file_ref)
            return child
        body = {"sys_primaryType": "SysEmbeddings", "sys_name": EMBEDDINGS_DOC_NAME, **file_ref}
        return self._call("POST", f"/api/documents/{parent_id}", json=body).json()["sys_id"]

    # --- Search (OpenSearch) -----------------------------------------------

    def wait_for_indexing(self, timeout_s: int = 30) -> bool:
        """Wait until OpenArch has indexed recent changes; True when done.

        Indexing into OpenSearch runs in the background after each change,
        so a search right after an upload could miss the new chunks.
        """
        response = self._call(
            "GET",
            "/api/query/waitForFullTextSearchIndexing",
            params={"timeout": timeout_s, "refresh": True},
        )
        return response.json().get("indexing") == "done"

    def vector_search(
        self,
        vector: list[float],
        limit: int,
        doc_id: str | None = None,
        embedding_type: str = EMBEDDING_TYPE,
        text: str | None = None,
    ) -> list[dict]:
        """Return the `limit` chunks closest to `vector`, best first.

        With doc_id, only chunks of that document are searched (an HXQL
        filter). With text, the search is hybrid: OpenArch also ranks the
        chunks by these words (full text) and fuses both rankings with
        Reciprocal Rank Fusion, so sysembed_score becomes a rank score
        (about 0.03) instead of a similarity (about 0.5). Each hit has
        sysembed_id (the chunk id), sysembed_docId, sysembed_text and
        sysembed_score.
        """
        body = {"vector": vector, "embeddingType": embedding_type, "limit": limit}
        if text is not None:
            body["chunkFTS"] = text
        if doc_id is not None:
            # doc_id goes inside the query text, and it may come from an LLM
            # (the agent's tools). Only a real UUID gets in: uuid.UUID raises
            # ValueError on anything else, e.g. "x' OR sys_id <> 'x".
            doc_id = str(uuid.UUID(doc_id))
            body["query"] = f"SELECT * FROM SysContent WHERE sys_id = '{doc_id}'"  # noqa: S608 (a UUID, checked above)
        return self._call("POST", "/api/query/embeddings", json=body).json()["embeddings"]
