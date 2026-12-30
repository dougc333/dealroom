# Phase 9: Restructure by Domain — Implementation Plan

> Tasks are done one at a time, in order. Each ends with a **Review** step that is checked before the next task starts. Steps use checkboxes (`- [ ]`) to track progress. Claude writes all code and tests; each piece is explained before moving on (dev-com-lucca plugin: `modo-dev` + `professor`).

**Goal:** Reorganize the package by domain, following the FastAPI best-practices layout the 2026-12-10 code review pointed to, and replace the hand-made wiring (`create_app` holding the endpoints, `real_services()`, the `deps` dict, the lambdas, `_as_tool`) with FastAPI's `Depends` and LangChain's `@tool`. Same behavior, new layout.

**Architecture (the target agreed on 2026-12-16):**

```
src/contract_graphrag/
├── main.py              # FastAPI app: lifespan + include_router
├── config.py            # global settings (OpenAI, embedding model)
├── database.py          # Postgres: pool + checkpointer (conversation memory)
├── exceptions.py        # a service down → 503
├── embeddings.py        # the same model for chunks and questions
├── openarch/            # external service: client, config, constants, exceptions
├── neo4j_db/            # external service: client (driver + per-query timeout), config, exceptions
├── graph_model/         # the graph format, the contract between ingestion and chat: schema, normalize, quotes
├── chat/                # POST /ask: router, schemas, service, dependencies, exceptions, config
│   ├── agent/           # agent, prompt, sources
│   └── tools/           # the four tools with @tool, input checks, search
├── health/router.py     # GET /health
├── ingestion/           # runs apart (the Kubernetes Job), no router
│   ├── pipeline, parse, clean, chunking, parquet, ingest, subset
│   ├── extraction/
│   └── graph/
└── evaluation/          # unchanged
```

- **The API never imports `ingestion/`.** Today it does in four places (clause categories, party-name normalization, the quote check, embeddings). Those move to `graph_model/` and `embeddings.py`, and a test fails if any API module imports `ingestion`.
- **Tests mirror the packages** (`tests/unit/chat/`, `tests/unit/openarch/`...). API tests use `app.dependency_overrides`, not a `Services` object handed to `create_app`.
- **Each task is one move**, done so that `make check` passes at the end of it: files are moved with `git mv` (history kept), imports are updated, and the tests of the moved code move with it.

**Tech Stack:** FastAPI (`APIRouter`, `Depends`, lifespan), LangChain `@tool`, Pydantic Settings, pytest. Nothing new to install.

**Spec:** `docs/spec.md` (section 9, phase 9). Source of the requests: `notes/plano-refactor.md` (not committed).

## Global Constraints

- **Done when:** the layout above is in place; `make check` exits 0 locally and in CI, with `tests/` now type-checked too; the same offline tests pass (375, plus the new ones); the API image starts with `uvicorn contract_graphrag.main:app` and answers `GET /health` on Docker Compose.
- **No behavior change** to `/ask` and `/health`: same request, same response, same status codes (409, 503, 504, 500).
- **One move per commit**, with `git mv`, so `git log --follow` keeps each file's history. **A move and an edit never share a commit:** git finds a rename by comparing contents (50% alike or more), so a file moved and rewritten at once loses its history. Found in Task 2, where the first commit had to be redone as two.
- **No paid call** unless asked first.
- **The repository is in English only.**

## Cost estimate

No OpenAI call in the offline tests. **US$ 0.** Optional at the end, only if approved: the cheap integration run (`pytest -m integration --ignore=tests/integration/test_extract_vitamin.py`), about US$ 0.02.

## Decisions to confirm before Task 1

- **D1. Start with `app.py`, the file you work in most.** The endpoints come out of `create_app` into `chat/` and `health/`, and `main.py` holds the lifespan. Before any move, a test that runs the lifespan (`with TestClient(app)`) is written first: none exists today, which is why the `lifespan` move broke start-up silently in phase 8.
- **D2. Old conversations in Postgres are dropped.** `memory.py` allows only the classes named in `SAVED_TYPES` (`contract_graphrag.agent.agent.FinalAnswer`, `Source`) to be read back. Moving `agent.py` changes those names, so conversations saved before the move would no longer load. They are local test conversations; the alternative (keeping the old names readable) adds code that exists only for data nobody needs.
- **D3. Config is split as in the guide.** A global `config.py` plus one `config.py` per service or domain (`openarch/`, `neo4j_db/`, `chat/`), each a `BaseSettings` with `lru_cache`. Consequence: `POSTGRES_URL` becomes required for the API (today it is optional and fails only at the first question).
- **D4. Scripts and Kubernetes follow the moves.** `Dockerfile` (`contract_graphrag.main:app`), `k8s/ingest-job.yaml` (`contract_graphrag.ingestion.pipeline`) and every `scripts/` import are updated in the task that moves their target; ty catches the scripts no test imports.
- **D5. `conversations/` is not in this phase.** It is phase 10 (`GET /conversations/{thread_id}` with repository + service). This phase leaves room for it, nothing more.

## Tasks

### Task 1: A test that runs the lifespan

- [x] Test in `tests/unit/test_api.py`: `with TestClient(create_app(fake services))` starts and stops the app (runs the lifespan) and `/health` answers; `real_services` is replaced by one that fails if called.
- [x] Test that the lifespan, with no services given, opens the real ones (`real_services` replaced by a fake that records it was entered and exited).
- [x] Both pass on the current code: they pin today's behavior before it moves (98c27a9).
- [x] **Review:** with the phase 8 `lifespan` move applied again, both fail with `NameError`; the 16 older tests did not see it.

### Task 2: `app.py` → `main.py`, `chat/`, `health/`, `exceptions.py`

- [x] `chat/schemas.py` (`AskRequest`, `AskResponse`), `chat/exceptions.py` (`ConversationBusy` 409, `AgentStopped` 504), `chat/service.py` (`BusyThreads` with `hold()`, `answer_question`), `chat/router.py` (`POST /ask`, a plain `def`).
- [x] `health/router.py` (`GET /health`).
- [x] `exceptions.py`: `SERVICE_ERRORS`, `ServiceDown` (503), the 500 handler.
- [x] `main.py`: lifespan at module level (it asks `app.state` whether services were given), `include_router` for both. `Dockerfile` CMD, `scripts/` and `evaluation/experiment.py` updated.
- [x] Tests: `tests/unit/chat/test_ask.py`, `tests/unit/health/test_health.py`, `tests/unit/test_main.py`, shared fakes in `tests/api_fakes.py`; 377 pass.
- [x] **Review:** router → service → agent; done as two commits, the rename alone (4a62f1e) then the split (9c8b7e9), so `git log --follow` reaches back to phase 5.

### Task 3: `Depends` instead of `Services`, `real_services()` and the lambdas

- [x] `chat/dependencies.py`: `get_ask` and `get_busy`, built on a shared `get_clients` (`dependencies.py`) that reads `app.state.clients`, where the lifespan puts what `clients.open_clients()` opened. Changed from the plan: one `Clients` dataclass and one `get_clients`, not a `get_agent`, `get_settings`... per client; `get_ask` keeps the closure that hides the agent and settings from the service.
- [x] `health/dependencies.py`: `get_checks` gets its clients the same way; `functools.partial` replaces the `lambda` for Postgres.
- [x] Tests use `app.dependency_overrides` instead of handing a `Services` object to `create_app`; `Services`, `real_services()` and `create_app(services)` are gone. New test: `/health` with no override goes through `get_clients` and `get_checks`.
- [x] **Review:** what `Depends` does at each request, walked through `POST /ask` part by part; the lifespan test before and after.

### Task 4: External services as packages: `openarch/`, `neo4j_db/`, `database.py`

- [x] `openarch.py` → `openarch/client.py` (a87fa5b, rename only), then `constants.py` and `exceptions.py` (59c3abf). The client no longer imports `ingestion/parquet.py`: a test loads it in a fresh interpreter and checks that neither pyarrow nor `contract_graphrag.ingestion` comes along.
- [x] `tools/timeout.py` → `neo4j_db/client.py` (2ddc7d9, rename only), then `exceptions.py` with `GraphQueryTimeout` (299414f).
- [x] `agent/memory.py` → `database.py` (7b4e339, rename only). `SAVED_TYPES` still names `contract_graphrag.agent.agent`, which is right until Task 6 moves it.
- [x] Config split for these services (D3), as four commits, one per owner (approved 2026-12-17):
  - [x] 6a. `openarch/config.py`: `OpenArchSettings` (`openarch_url`, `openarch_user`, `openarch_password`); `OpenArchClient.from_settings` takes it (19ae794).
  - [x] 6b. `neo4j_db/config.py`: `Neo4jSettings` (`neo4j_uri`, `neo4j_user`, `neo4j_password`, `neo4j_query_timeout_s`), same defaults as today (bc25922). `tool_deps` takes the query time limit as a number.
  - [x] 6c. `PostgresSettings` inside `database.py` (one file, not a package), `postgres_url` required; pydantic replaces the `RuntimeError` in `open_checkpointer` (3d2d71b).
  - [x] 6d. `chat/config.py`: `ChatSettings` with `agent_recursion_limit`, `agent_timeout_s`; the spec defaults (12 steps, 60 s) stay (473c235).
  - Global `config.py` keeps `openai_api_key`, `embedding_model`, `embedding_dimensions`, `llm_model`. Each `get_*_settings` uses `lru_cache`, like `get_settings`.
  - **Changed from D3:** D3 said the API "fails only at the first question" without `POSTGRES_URL`. That was true before phase 8; since the lifespan runs `open_checkpointer`, the API already stops at start-up (`RuntimeError`). Making the field required changes only who reports it (pydantic). The gain of the split is that each part asks only for its own variables: the ingestion Job never reads `POSTGRES_URL`.
  - **Changed in 6d (approved 2026-12-17):** the limits are read in three places that also need the global settings (`chat_model` needs `llm_model` and the key). So the limits travel as a parameter: `chat_model(settings, timeout_s)`, `embeddings_client(settings, timeout_s)`, `build_agent(..., limits=)` and `ask(..., limits=)`, defaulting to `DEFAULT_LIMITS` (`ChatSettings.model_construct()`, the spec values without reading the environment). `Clients` carries `limits` for `get_ask`. `tests/unit/test_config.py` was removed; its default-limits test moved to `tests/unit/chat/test_chat_config.py`.
  - Test names: a second `test_config.py` in another folder breaks pytest collection (no `__init__.py` in `tests/`), so the new ones are `test_openarch_config.py`, `test_neo4j_config.py`, `test_postgres_config.py`, `test_chat_config.py`.
- [x] **Review:** the config before and after; why each service has its own package (2026-12-17). Commits are made only after the user's OK from 6c on (his request, 2026-12-17). 386 tests pass.

### Task 5: `graph_model/` and `embeddings.py`: the code both sides share

- [x] `extraction/schema.py` → `graph_model/schema.py` (5987413); `graph/normalize.py` → `graph_model/normalize.py` (1b6f94b); `extraction/verify.py` → `graph_model/quotes.py` (cbfe3bf): the whole file is the quote check, so it moved whole. Each a rename only.
- [x] `ingestion/embeddings.py` → `embeddings.py` (72c4f91, rename only; one `monkeypatch.setattr` names the module as a string and changed with it).
- [x] Test (`tests/unit/test_api_boundary.py`, b2d4640): a fresh interpreter imports `contract_graphrag.main` and lists the `ingestion`, `extraction` and `graph` modules it loaded; the list must be empty. **Changed from the plan:** not an `ast` read of every module outside `ingestion/` and `evaluation/`. Until Task 7, `extraction/`, `graph/` and `pipeline.py` sit outside `ingestion/` and import each other, so that test would stay red past this task. Importing `main` checks exactly what the API loads, imports of imports included.
- [x] **Review:** the four API → ingestion imports, gone; the boundary test, red before (four ingestion modules loaded), green after (2026-12-17). Found on the way: the first version matched names with `startswith("...graph")`, which also caught `graph_model`; it now matches a package or `package.`. A temporary forbidden import turned it red. `pyarrow` still loads with the API, through the Neo4j driver's optional dependencies, not our code. 387 tests pass.

### Task 6: `chat/agent/` and `chat/tools/` with `@tool`

- [x] `agent/` → `chat/agent/` (8f8d3ac, rename only; `agent.py` and `sources.py` change one import line each). `SAVED_TYPES` names `contract_graphrag.chat.agent.agent` (D2). `agent/tools.py` went along to `chat/agent/tools.py`: it is where the tools become LangChain tools.
- [x] `tools/` → `chat/tools/` (ca04086, rename only, README command too; c5fa0c5 for the command written inside `check.py`), `retrieval/search.py` → `chat/tools/search.py` (51eab37); `retrieval/` is gone.
- [x] Snapshot first (2283f0b): `tests/fixtures/tool_schemas.json` holds the name, description and JSON Schema of the four tools and the baseline's `search_chunks`, written from `_as_tool`. A one-word change to a description turns it red.
- [x] `_as_tool` replaced by `@tool` (7ac626b): each tool is a `@tool` closure made inside `build_tools`, calling the phase 4 function with its clients; `as_json` does what `run` did (JSON, or `Error: ...` for a `ToolInputError`). The snapshot passed unchanged on the first run; the four `ty: ignore` lines are gone (0 left in `src/` and `scripts/`). **Changed from the plan:** the `functions=` path of `build_tools` is gone; tests make their fake tools with `@tool` and test `as_json` directly. `InjectedToolArg`/`ToolRuntime` was set aside: it would change how the agent is invoked (`context=`) and the phase 4 functions could no longer be called directly.
- [x] **Added (approved 2026-12-17):** `ToolClients` dataclass instead of the `deps` dict (24d99d9), so ty checks client names (a misspelled `clients.oaa` fails `ty check`). It surfaced a type mismatch the dict hid: the graph tools said `driver: Driver`, but the API passes a `TimedDriver`; `GraphDriver = Driver | TimedDriver` now says so. `tool_deps` is `tool_clients`.
- [x] **Review:** `_as_tool` and `@tool` side by side; the tool schemas before and after are equal (the snapshot test). 389 tests pass.

### Task 7: `ingestion/` holds everything that runs before the API

- [x] `pipeline.py` → `ingestion/pipeline.py` (ca6e841); `extraction/` → `ingestion/extraction/` (ff51ed3); `graph/` → `ingestion/graph/` (3f6001b). Rename only: imports, their order, the Ruff per-file path of `prompt.py`, and the pipeline's `LOAD` module string, which `python -m` runs in a subprocess.
- [x] Added: `test_every_step_names_a_module_that_exists` (3c95652). The pipeline tests fake the subprocess, so a stale `INGEST`/`LOAD` string stayed green; `find_spec` now checks both names.
- [x] `k8s/ingest-job.yaml`, README commands, `docs/evaluation/clause-check.md` and the `Run:` lines in the module docstrings updated (773e34e). `scripts/` named none of the moved modules. Left for Task 9: the README "Repository layout" tree (stale since Task 2) and the figures `docs/delivery-pipeline.svg` and `docs/extraction-pipeline.svg`, which are generated from JSON.
- [x] The boundary test watches one package, `contract_graphrag.ingestion` (df57082); a deliberate import of `ingestion.graph.neo4j_load` from `chat/tools/search.py` turned it red.
- [x] **Review:** the tree matches the target above, apart from the Task 3 changes recorded there (`clients.py`, the shared `dependencies.py`, `health/dependencies.py`). 391 tests pass (`make check`).

### Task 8: Tests mirror the packages; `tests/` joins the type check

- [x] The remaining tests move under `tests/unit/<package>/` (ab3ddd5 to 3124f2b, rename only, 391 tests at each commit). Left in `tests/unit/`: the tests of top-level modules (`main`, `api_boundary`, `embeddings`, `postgres_config`, `memory_startup`) and `ground_truth`, which checks the fixtures. `tests/integration/` stays flat: it tests the system, not one package.
- [x] Added: `tests/paths.py` (1cdcef5). Twelve tests found their files with `Path(__file__).parents[n]`, which breaks when a file moves deeper; the paths now live in one place.
- [x] `[tool.ty.src]` includes `tests` (3c79ff3): 83 diagnostics, fixed in four groups.
  - Stand-in clients for the tool tests, `tests/fake_clients.py` with `cast` (46d8fe4): 83 → 67.
  - `str | None` narrowed with `assert ... is not None` before use (951b183): 67 → 32.
  - Class fakes (`FakeDriver`, `FakeOpenArch`, the embeddings client) cast where they are handed over (7a667a8): 32 → 13.
  - The rest (9503e84): the openai SDK now uses `httpx2`, so its errors are built with `httpx2.Request`; four deliberate wrong values keep a `# ty: ignore[rule]` with the reason; `fake_llm._get_ls_params` matches its parent's signature. 13 → 0.
- [x] **Review:** `make check` type-checks the tests; a deliberate `BROKEN: int = "text"` in a test made ty report it. 391 tests pass. Not run: the two integration tests touched (`test_agent_memory`, `test_graph_tools`), Docker was down; they run in Task 9.

### Task 9: Docker check and documentation

- [x] Integration tests against Docker Compose, the free ones: 33 passed, including the two tests touched in Task 8 (`test_agent_memory`, `test_graph_tools`). The paid ones (`test_agent`, `test_ingest`, `test_search_tool`, `test_extract_vitamin`) were not run.
- [x] `docker build`, then the image on the Compose network with `localhost` in `.env` changed to the service names: `GET /health` answered 200, Neo4j, OpenArch and Postgres all "ok". The first call answered 503 while OpenArch was still starting; the Dockerfile did not change in this phase. The first build hung for two hours fetching the base image: Docker Desktop's internal proxy stopped answering, a restart of Docker did not fix it, a restart of the Mac did.
- [x] README: the layout tree (f4edd98) and "How phase 9 works" (5ec0613).
- [x] Found while checking the docs, not in the plan:
  - The README search example ("Running it", step 5) had three broken lines since the moves: `retrieval.search`, `OpenArchClient` imported from the package, and `from_settings` given the global settings in place of `OpenArchSettings` (08f5e2c). Its free part now runs, and the whole example passes ty. No test reads the README; a check of its code examples is left as a suggestion.
  - 9 figures named old module paths, and the "Run:" lines of phases 2 and 4 named modules that no longer exist. Updated in the 3 figures with a JSON source, regenerated by the script (972b8e7), and in the 6 SVG-only figures, text only (8dd7eca); each one rendered and checked.
  - The spec has no layout section (the plan assumed one); it names no module path, so it needed no change.
- [x] **Review:** README and spec read; this plan updated. 391 tests pass (`make check`).

### Task 10: Findings of the pre-PR review

The `dev-com-lucca:revisor` subagent read the branch against `main` (2026-12-22): `make check` green, behavior of `/ask` and `/health` unchanged, three findings, each reproduced by a mutation that left all 391 tests green. All three accepted.

- [x] **10a. Tool arguments go by name.** The `@tool` closures in `chat/agent/tools.py` passed the arguments to the phase 4 functions by position: swapping `expires_before` and `expires_after` kept every test green (`_as_tool` passed `**kwargs`, so this gap is new in this phase). Test first: each tool, given a distinct value per argument, must hand each one to the parameter of the same name.
- [x] **10b. The chat limits have no default on the way to the agent.** `tool_clients`, `build_agent` and `ask` took `limits=DEFAULT_LIMITS`: a forgotten argument would silently drop the `.env` values, and no offline test ran `get_ask`. The default goes, so ty requires the argument, and a test runs `get_ask` with fake clients (`ensure_tables()` called, the limits reach `ask`).
- [x] **10c. `docs/evaluation/phase-4-tools.md`** names `contract_graphrag.tools.check`; it is `contract_graphrag.chat.tools.check`.
- [x] **Review:** each mutation the reviewer used now fails: the argument swap fails the new tool test (a766fa1), the dropped limits and `ensure_tables()` fail the `get_ask` test (1ef6fb5), and the limits dropped in `clients.py` fail `ty check` (a582952). No old module path is left outside the plans. 396 tests pass (`make check`). Not run: `test_agent` (paid) and `test_agent_memory` (needs Docker), changed only to pass `limits`, which ty checks.
