# Phase 10: Conversations — Implementation Plan

> Tasks are done one at a time, in order. Each ends with a **Review** step that is checked before the next task starts. Steps use checkboxes (`- [ ]`) to track progress. Claude writes all code and tests; each piece is explained before moving on (dev-com-lucca plugin: `modo-dev` + `professor`). Each commit waits for the user's OK.

**Goal:** `GET /conversations/{thread_id}` returns a conversation saved by `POST /ask`: each question with the answer and sources the client was given.

**Architecture:** a new domain, `conversations/`, with the layout of `chat/`:

```
src/contract_graphrag/conversations/
├── router.py        # GET /conversations/{thread_id}: read, hand over, return
├── schemas.py       # Conversation, Turn
├── dependencies.py  # the checkpointer from the lifespan's clients; 404 when the thread does not exist
├── service.py       # the saved messages → turns, with the same source check as /ask
└── repository.py    # read one thread's messages (agent.get_state; no SQL of our own)
```

```
GET /conversations/abc ─► router ─► dependencies: repository.messages(agent, "abc") ── none ─► 404
                                         │ messages
                                         ▼
                                    service.turns(messages) ─► Conversation (JSON)
```

- **The repository reads the conversation through the compiled agent** (`agent.get_state`), not the tables: their layout belongs to LangGraph and may change. Offline tests use an agent on LangGraph's `InMemorySaver`. **Changed in Task 3:** the plan said `saver.get_tuple`, but in LangGraph 1.2 a checkpoint holds only the channels that step changed (the last one had no `messages`); `get_state` puts the thread back together. It reads Postgres only: no LLM or tool call.
- **The service does not know where the messages come from;** its tests give it a list of messages.
- **`chat/` and `conversations/` share one source check:** the code that turns an answer and its sources into what the client sees moves out of `chat/service.py` into a function both call, so a read-back turn is the same as the `/ask` reply.

**Tech Stack:** FastAPI (`APIRouter`, `Depends`), LangGraph checkpointer (`get_tuple`), Pydantic, pytest. Nothing new to install.

**Spec:** `docs/spec.md`, section 9 (phase 10) and section 6 (API), which gains the new endpoint.

## Global Constraints

- **Done when:** a client reads back a thread it wrote with `POST /ask`: an integration test, real Postgres and a scripted LLM, sends two questions through the API and `GET /conversations/{thread_id}` returns both, each with the same answer and sources `/ask` returned. `make check` passes locally and in CI.
- **No behavior change to `/ask` and `/health`.**
- **No paid call.** Every test uses the scripted LLM. **Cost: US$ 0.**
- **The repository is in English only.**

## Decisions to confirm before Task 1

- **D1. A conversation is a list of turns, not raw messages.** Each turn: `question`, `answer`, `sources`. Tool calls and tool results stay out: they are the agent's working, and a client never saw them. *Alternative:* every message with its role (human, AI, tool), closer to what is stored but long, and the final answers would be JSON inside JSON.
- **D2. The answer and sources are checked again on read, with the code `/ask` uses.** The checkpointer saves the LLM's answer before the source check, so reading it raw could show a quote `/ask` dropped. Checking again with the thread's tool results up to that turn gives back what the client was sent. *Alternative:* save each `/ask` reply in a table of our own: exact, but a second copy of the conversation, with its own SQL and migrations.
- **D3. A question that got no answer stays, with `answer: null`.** When the agent stops (504), the question is saved and the answer is not. Showing it tells the client the question was asked. *Alternative:* leave it out.
- **D4. A `thread_id` with nothing saved is `404`; Postgres down is `503`** (through `SERVICE_ERRORS`, as `/ask`). The route is a plain `def`: the checkpointer is synchronous.

## Tasks

### Task 1: The contract in the spec

- [x] Spec 6.1 gains `GET /conversations/{thread_id}`; a new 6.4 shows the response (D1, D3); the errors table gains `404`. Errors and Configuration become 6.5 and 6.6; the two code comments that cite "spec 6.4" (the errors) now cite 6.5.
- [ ] **Review:** the response shape, read before any code.

### Task 2: One source check for `/ask` and the read-back

- [x] The last lines of `answer_question` (check the sources, add `UNVERIFIED` when none holds) move into a function that takes an answer, its sources and the tool results and returns the text and the kept sources. `answer_question` calls it.
- [x] Refactor only: the `/ask` tests pass unchanged; a test of the function on its own (sources kept, all dropped, none given). **Changed from the plan:** `check_sources` already lived apart in `chat/agent/sources.py`, so only the warning rule moved, as `shown_answer` next to it; each caller runs `check_sources` itself, and `/ask` keeps logging the dropped sources.
- [ ] **Review:** why the read-back must call the same code (D2).

### Task 3: `conversations/repository.py`

- [x] Test first, with `InMemorySaver`: a thread saved by the scripted agent is read back as its messages; an unknown thread gives `None`.
- [x] `messages(agent, thread_id)` with `agent.get_state`.
- [x] **Review:** what a checkpoint holds, shown on a real one: the last checkpoint had only `structured_response` and `__pregel_tasks`; `get_state` gave the four messages (question, tool call, tool answer, final answer). An unknown thread gives `{}`. 401 tests pass.

### Task 4: `conversations/service.py`: messages → turns

- [x] Tests on message lists: one turn; two turns; a second turn that cites a tool result of the first (the `/ask` rule, phase 5 review finding 5); a stopped turn (D3); a turn whose sources all fail.
- [x] `turns(messages)`: split at each human message; the final answer is the last AI message with no tool call; the check of Task 2 with the tool results so far.
- [x] **Review:** the split walked through on the two-turn test. `schemas.py` (`Turn`, `Conversation`) came in this task, since the service returns `Turn`. 406 tests pass.

### Task 5: The route

- [x] `schemas.py` (`Turn`, `Conversation`), `dependencies.py` (the saver from `get_clients`; a dependency that reads the thread and raises 404), `router.py` (`GET /conversations/{thread_id}`, plain `def`, `responses` for 404 and 503), `include_router` in `main.py`.
- [x] API tests with `dependency_overrides`: 200 with the turns, 404, 503 with Postgres down. Only `get_clients` is replaced, so `valid_conversation`, the repository and the service run for real on an in-memory agent. Added: `exceptions.py` (`ConversationNotFound`, 404); `valid_conversation` calls `ensure_tables()` first, as `/ask` does, since Postgres may come up after the API.
- [x] **Review:** the request path, router → dependency → repository → service. 409 tests pass.

### Task 6: Done-when test, docs

- [x] Integration test (real Postgres, scripted LLM, free): two `POST /ask` on one thread, then `GET /conversations/{thread_id}` returns both turns equal to the `/ask` replies.
- [x] README: status table and "How phase 10 works", with a figure from the pipeline JSON format (`docs/conversations-pipeline.json` → `.svg`, rendered and checked); the layout tree and the "Ask the agent" step name the new endpoint.
- [x] **Review:** `make check` (409 tests); the done-when test passes, and fails when the re-check on read is turned off; the 35 free integration tests pass, `test_agent_memory` included (not run since phase 9); the README read.

### Task 7: Before the PR

- [x] `dev-com-lucca:revisor` on the branch (2026-12-23): `make check` green, layers clean, the 66 real threads in the local Postgres all read without error (read-only, no LLM). Three findings, each reproduced; all fixed, the user having asked to work without stopping:
  - **1 (critical).** The step limit can fire on a middleware step *after* the LLM's final answer (5 tool calls at limit 12): `/ask` returned 504 while the thread saved the answer, so the read-back showed a reply the client never got. Fixed at the cause, in `ask()`: an answer already given is kept, as a late one already was for the time limit (bc4341e). `/ask` now answers 200 in that case: a change to `/ask`, the only one in this phase.
  - **2 (important).** `thread_id` `user/42` (any string is accepted by `/ask`) could not be read back: the route is now `{thread_id:path}` (bda25c6).
  - **3 (minor).** `answer: null` also covers 503 and 500 (the question is saved before the LLM runs); the schema comment, spec 6.4 and README said 504 only. Text fixed; a test pins the 503 case.
- [ ] PR text, push and PR only with the user's yes.
