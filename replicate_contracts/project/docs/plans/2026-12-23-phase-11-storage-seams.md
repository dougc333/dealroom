# Phase 11: Storage Seams — Implementation Plan

> Tasks are done one at a time, in order. Each ends with a **Review** step. Claude writes all code and tests (dev-com-lucca plugin: `modo-dev` + `professor`). On 2026-12-23 the user asked for this phase to run without stopping: decisions below were taken by Claude, with the alternatives written down, and commits, push, PR and merge go ahead once `make check` and CI pass.

**Goal:** Two seams the 2026-12-15 review asked for. (1) The agent's search depends on a small vector store interface, with OpenArch as one implementation, so the vector database can change without touching the tools. (2) One HTTP client for the API, opened at start-up and closed at shutdown, shared by every service the API calls over HTTP (OpenArch and OpenAI).

**Why one HTTP client (the review asked for the reason first):** in Kubernetes the API is a long-running pod among others. Today it builds three HTTP clients, each with its own connection pool: OpenArch's (never closed), and one inside each OpenAI client (chat model, embeddings). One client gives one place for the settings that matter there: the connection limit (how many sockets one pod may open), keep-alive reuse (fewer TLS handshakes), the time limit, and a clean close when Kubernetes stops the pod (SIGTERM → lifespan exit). It is also the one place to add a header or tracing later.

**Architecture:**

```
src/contract_graphrag/
├── vector_store.py        # NEW: ChunkHit + VectorStore (a Protocol): search(vector, limit, doc_id, text)
├── http_client.py         # NEW: open_http_client(): the one httpx2.Client (connection limits, timeout)
├── openarch/
│   ├── client.py          # takes the shared http client instead of building its own
│   └── vector_store.py    # NEW: OpenArchVectorStore: VectorStore over OpenArchClient.vector_search
└── chat/tools/search.py   # depends on VectorStore, not on OpenArchClient
```

```
question ─► search.py: embed (OpenAI) ─► VectorStore.search(vector, ...) ─► list[ChunkHit]
                                              │ OpenArchVectorStore (API)
                                              │ FakeVectorStore (unit tests)
```

**Tech Stack:** `typing.Protocol`, `httpx2` (the HTTP library the openai SDK is built on; already installed with it, now declared), FastAPI lifespan. `httpx` is dropped from our code and from the direct dependencies.

## Global Constraints

- **Done when:** the tools depend on `VectorStore`; the unit tests of the search tool run on a fake store, with no HTTP; the API opens one `httpx2.Client` and OpenArch, the embeddings client and the chat model all use it; `make check` passes locally and in CI; the free integration tests pass.
- **No behavior change** to `/ask`, `/conversations`, `/health`.
- **No paid call. Cost: US$ 0.** English only.

## Decisions (taken without stopping; alternatives kept here)

- **D1. The interface is a `Protocol`, not an abstract base class.** Any class with a matching `search` method fits, the fake included, with no inheritance; ty checks it. *Alternative:* `abc.ABC`, which makes each implementation inherit and fails at construction instead of at type-check time.
- **D2. The interface covers what the API reads, not what ingestion writes.** `search(vector, limit, doc_id, text) -> list[ChunkHit]`. Ingestion (upload, mixins, Parquet) stays on `OpenArchClient`: a second vector database would need its own loader anyway, and an interface for writes nobody else implements is speculation. *Alternative:* a full store interface with `put_chunks` too.
- **D3. Embedding stays outside the store.** `search.py` embeds the question and hands the vector over, so a store only searches. *Alternative:* the store embeds (some vector databases can), which would tie the embedding model to the store.
- **D4. Our code moves from `httpx` to `httpx2`.** The OpenAI SDK only accepts an `httpx2.Client`, so one shared client means OpenArch uses `httpx2` too. Same API (`Client`, `MockTransport`, `TransportError`). *Alternative:* two shared clients, one per library: half the point lost.
- **D5. `OpenArchClient` must be given its http client** (no default). Scripts and the ingestion Job open one with `open_http_client()` too. Phase 9 showed that a default argument hides a forgotten one.

## Tasks

### Task 1: `VectorStore` and `OpenArchVectorStore`

- [ ] Test first: `OpenArchVectorStore.search` turns OpenArch's hits (`sysembed_*`) into `ChunkHit`s and sends the vector, the limit, the doc filter and the words (MockTransport).
- [ ] `vector_store.py` (`ChunkHit` moves here from `search.py`, `VectorStore`), `openarch/vector_store.py`.
- [ ] **Review:** the Protocol, and why the fake needs no inheritance.

### Task 2: The tools depend on `VectorStore`

- [x] `search.py` and `text_tools.py` take `store: VectorStore`; `ToolClients.oa` becomes `store`; `clients.py`, `check.py`, `scripts/evaluate.py` build an `OpenArchVectorStore`.
- [x] `tests/fake_vector_store.py`: `FakeVectorStore` returns given hits and records each call. `test_text_tools.py` uses it: no HTTP, no `monkeypatch` of the HTTP layer. The tool schema snapshot is unchanged.
- [x] **Review:** the search path before and after; `grep` shows no `OpenArchClient` under `chat/` except `chat/tools/check.py`, the phase 4 script, which builds its own clients like `scripts/` do. `tests/fake_clients.py` uses the fake store too. 416 tests pass.

### Task 3: `httpx` → `httpx2`

- [x] `openarch/client.py`, `exceptions.py` (`SERVICE_ERRORS`), `scripts/ask_examples.py` and the tests import `httpx2`. `pyproject.toml`: `httpx2` declared, `httpx` removed.
- [x] **Review:** `make check`; nothing imports `httpx` (`grep`). `uv add httpx2>=2.17.0`, `uv remove httpx`. 416 tests pass.

### Task 4: One shared HTTP client

- [x] `http_client.py`: `open_http_client()`, a context manager.
- [x] `OpenArchClient(base_url, user, password, http=...)`: base URL, login and repository header go with each request. `from_settings(settings, http)`.
- [x] `chat_model(settings, timeout_s, http)` and `embeddings_client(settings, timeout_s, http)` pass it to OpenAI (`http_client=`).
- [x] `open_clients()` opens it in its `with`, so it closes at shutdown; scripts and the ingestion entry points open their own.
- [x] Tests first: the three clients the API builds hold the same `httpx2.Client`; the client is closed when `open_clients()` exits; OpenArch requests still carry the base URL, login and repository header.
- [x] **Review:** the lifespan before and after. **Changed from the plan:** `build_agent` no longer builds the chat model when none is given; the caller passes `model=chat_model(..., http)`, so `model` is required and `limits` (used only for that model) left `build_agent`. A default would have hidden a model built without the shared client. `Clients` gained `http`. 420 tests and the 35 free integration tests pass.

### Task 5: Docs and checks

- [x] Free integration tests (35 pass); the API image on the Compose network answers `/health` 200 (all "ok"), `/conversations/never-asked` 404, and reads a real saved thread back (1 turn, 2 sources).
- [x] README: status table, "How phase 11 works" with a figure (`docs/storage-seams-pipeline.json` → `.svg`, rendered and checked), layout tree.
- [x] **Review:** `make check` (420 tests), the README read.

### Task 6: Before the PR

- [x] `dev-com-lucca:revisor` (2026-12-23): `make check` green, 29 free integration tests, the API up with the real `.env` (`/health` 200, the shared client closed after shutdown, each call's own timeout reaching its request). Five findings, all fixed:
  - **1 (important).** The cap of 20 connections, shared by OpenArch and OpenAI, made calls queue under load (the OpenAI client alone allowed 1,000; reproduced: 40 calls at once, half waited). Now 40 worker threads × 4 calls per question = 160, and a test keeps it above that (b3c92ad).
  - **2 (important).** The `open_clients` test checked OpenArch only; it now records the client the chat model and the embeddings client get. A separate client for the chat model fails it (b3c92ad).
  - **3 (minor).** `chat/tools/check.py` opened a loose `httpx2.Client()` and closed it only on success; it now uses `open_http_client()` in a `with`, and its OpenAI client shares it.
  - **4 (minor).** This plan promised a User-Agent `open_http_client()` does not set: text fixed.
  - **5 (minor).** `search.py`'s docstring still described OpenArch's ranking: it now describes the hybrid search as the `VectorStore` contract.
- [ ] PR, CI, merge.
