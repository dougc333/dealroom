# Phase 5: Tools to Answers — Implementation Plan

> Tasks are done one at a time, in order. Each ends with a **Review** step that is checked before the next task starts. Steps use checkboxes (`- [ ]`) to track progress. Claude writes all code and tests; each piece is explained before moving on (dev-com-lucca plugin: `modo-dev` + `professor`).

**Goal:** An agent that answers a question about the 30 contracts by choosing, step by step, which of the four phase 4 tools to call, and returns the answer with its sources; served by a FastAPI `POST /ask`, with the conversation kept in Postgres and every step traced in LangSmith.

**Architecture:** A new `agent/` package. `agent/tools.py` wraps the four phase 4 functions as LangChain tools with their clients bound, so the LLM sees only its own arguments. `agent/agent.py` builds the Deep Agents agent (`create_deep_agent`) with those tools, a system prompt, a structured final answer (`answer` + `sources`) and a Postgres checkpointer. `agent/sources.py` checks every source: its quote must be written, word for word, in a tool result of the same turn that carries its `chunk_id` (the phase 2 rule, applied to the answer). `api/` holds the FastAPI app.

**Tech Stack:** Python 3.12, uv, `deepagents` (on LangChain `create_agent` and LangGraph), `langchain-openai`, `langgraph-checkpoint-postgres` + `psycopg`, `fastapi` + `uvicorn`, `langsmith`, pytest.

**Spec:** `docs/spec.md` (sections 5, 6, 8.1, 9 phase 5)

## Global Constraints

- Done when (spec 9, phase 5): "`curl` answers the example questions in 5.2 with sources, and the traces show the tool path".
- Request and response exactly as spec 6.2; errors as spec 6.4 (`422`, `503`, `504`, `500`, never a stack trace to the client).
- Limits from spec 9.1: `AGENT_RECURSION_LIMIT=12`, `AGENT_TIMEOUT_S=60`.
- Model: `LLM_MODEL` from `.env` (`gpt-5.4-mini` today), `temperature=0`.
- Unit tests offline, with a fake chat model that plays a script of tool calls: no key, no network, no cost. Anything calling OpenAI, Postgres, Neo4j or OpenArch is marked `integration`; a test that calls the LLM says its cost before it runs.
- New dependencies are installed only after the user's yes (Task 1).
- Keys only in `.env`; `.env.example` gets the new names with empty values.
- Repository in English only; personal notes in `notes/` (gitignored).

## Review Focus

1. A question no tool can answer ("What is the capital of France?", or a company not in the graph). Expected: the agent says it did not find it, with no sources; it does not invent one (Tasks 3, 5).
2. A source whose quote is not in any tool result of the turn (the LLM paraphrased or invented it). Expected: the source is dropped and logged, never returned (Task 5).
3. A tool error (`party="Exite"`). Expected: the agent reads the error, retries with a name from the list, and answers (Task 2).
4. A follow-up in the same `thread_id` ("and which of those are governed by New York law?"). Expected: the agent uses the previous turn; with a new `thread_id` it does not (Task 6).
5. A question that makes the agent loop. Expected: it stops at 12 steps or 60 seconds and the API returns `504` (Task 7).
6. Neo4j, OpenArch or Postgres down. Expected: `/health` says which one and returns `503`; `/ask` returns `503`, not `500` (Task 8).
7. Two questions at once in one `thread_id`. Expected: the second gets `409` and the saved conversation keeps both turns of the first, in order (Task 8).

## Decisions taken before Task 1 (proposed; the user confirms at the plan review)

- **D1. Deep Agents, but only what we use.** `create_deep_agent` adds its own tools by default (a to-do list, a file system, sub-agents). Task 1 prints the exact tool list the LLM receives. Unneeded tools are extra text the model reads on every step and extra ways to go wrong, so the ones the spec does not need are switched off where the library allows it; if it does not, we fall back to LangChain `create_agent` (the layer under Deep Agents, same tools and checkpointer) and record it in the spec.
- **D2. The tool wrapper is ours.** Each phase 4 function becomes a LangChain tool with its clients bound (`driver`, `oa`, `openai_client`, `settings`), the docstring as description and only the LLM's arguments in the schema. A `ToolInputError` is returned to the LLM as the tool's text answer (it can retry); any other exception is not caught (it is a bug or a service down, and must reach the API).
- **D3. The final answer is structured.** The agent ends with `{answer, sources: [{chunk_id, quote}]}` (structured output). `doc_id` is filled by our code from the tool results, not by the LLM.
- **D4. Sources are checked, not trusted.** A source is kept only if its `quote` is written word for word in a tool result of this turn that carries the same `chunk_id` (search text, clause quote). The tools that return no text (`filter_contracts`, `get_graph_context`) prove a fact with a `chunk_id` but no quote; for those the agent is told to fetch the passage (`search_chunks` with `doc_id`, or `get_contract_details`) before citing. An answer with no valid source says so, as spec 6.2 requires.
- **D5. Memory is LangGraph's checkpointer.** `PostgresSaver` on the Compose Postgres, keyed by `thread_id`; the API creates a `thread_id` (UUID) when none is sent. The agent never calls memory as a tool (spec 5.4).
- **D6. LangSmith is switched on by environment variables only** (`LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`); no tracing code. Needs a free LangSmith account (Task 9); without the key everything else works.

---

### Task 1: Dependencies and a look inside Deep Agents

**Files:**
- Modify: `pyproject.toml`, `uv.lock`, `.env.example`, `src/contract_graphrag/config.py`
- Create: `scripts/show_agent_tools.py` (prints what the LLM receives; kept as a learning aid)

- [x] **Step 1:** Ask for the yes; `uv add deepagents langchain-openai langgraph-checkpoint-postgres "psycopg[binary]" fastapi uvicorn langsmith`.
- [x] **Step 2:** Settings: `agent_recursion_limit=12`, `agent_timeout_s=60`, `langsmith_*` optional; `.env.example` updated. Unit test for the defaults.
- [x] **Step 3:** Script: build `create_deep_agent` with no tools of ours and print the system prompt and the tool definitions it would send (no LLM call).
- [x] **Review:** show the list; decide D1 with the user (keep, switch off, or `create_agent`). Found: with no tools of ours, `create_deep_agent` sends 8 tools of its own (`ls`, `read_file`, `write_file`, `edit_file`, `delete`, `glob`, `grep`, `task`), about 10,400 characters (~2,600 tokens) on every step; it adds nothing to our system prompt. Decided: Deep Agents stays (it is part of the agreed stack); the 8 tools are hidden with `HarnessProfile(excluded_tools=...)` registered for `openai:<LLM_MODEL>` (`excluded_middleware` refuses `FilesystemMiddleware` and `SubAgentMiddleware`: they are required scaffolding). The profile API is marked beta.
- [ ] **Step 4: Commit** `build: agent dependencies and settings`

### Task 2: The four tools as LangChain tools

**Files:**
- Create: `src/contract_graphrag/agent/__init__.py`, `src/contract_graphrag/agent/tools.py`
- Test: `tests/unit/test_agent_tools.py`

**Interfaces:**
- Produces: `build_tools(driver, oa, openai_client, settings) -> list[BaseTool]`.

- [x] **Step 1: Failing tests:** the schema of each tool has only the LLM's arguments (no `driver`); the description is the phase 4 docstring; a `ToolInputError` comes back as text; the result is the JSON of the Pydantic model.
- [x] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS; full suite green.
- [x] **Review:** print one tool's JSON Schema, side by side with the function signature. Done: 6 tests; the description is the docstring without the code's indentation (`inspect.cleandoc`).
- [ ] **Step 5: Commit** `feat(agent): the four tools for the agent`

### Task 3: System prompt

**Files:**
- Create: `src/contract_graphrag/agent/prompt.py`
- Test: `tests/unit/test_agent_prompt.py`

- [x] **Step 1:** Short prompt: what the corpus is, the four paths of spec 5.2, cite only what a tool returned, fetch the passage before quoting (D4), say so when nothing is found. Tests: length cap, every tool named, the citing rule present.
- [x] **Review:** read the prompt line by line. Done: 1,601 characters (~400 tokens); tool details stay in the docstrings; added "independent calls in the same step" because recursion_limit counts graph steps (about 4 tool rounds fit in 12).
- [ ] **Step 2: Commit** `feat(agent): system prompt`

### Task 4: The agent loop with a structured answer

**Files:**
- Create: `src/contract_graphrag/agent/agent.py`
- Test: `tests/unit/test_agent_loop.py` (fake chat model), `tests/integration/test_agent.py`

**Interfaces:**
- Produces: `build_agent(tools, settings, checkpointer=None)`; `ask(agent, question, thread_id) -> AgentAnswer` with `answer`, `sources` (unchecked), `tool_calls` (names in order), `tool_results`.

- [x] **Step 1: Failing unit test:** a fake model scripted to call `filter_contracts` and then answer; assert the tool ran, the path is recorded and the answer is parsed.
- [x] **Step 2:** Implement; unit tests PASS.
- [x] **Step 3:** Integration (paid, about US$ 0.02, said before running): "How many contracts bind Excite to an anti-assignment clause?" on the real graph; path is `filter_contracts → answer`.
- [x] **Review:** walk through the messages of the real run: the LLM's tool call, our tool's JSON, the final answer. Found on the first real run: the path was right (`filter_contracts`, count 4) but all four sources carried the same invented quote ("Excite may not assign this Agreement..."): `filter_contracts` returned chunk_ids and no text, and the LLM filled the `quote` field from its own knowledge instead of fetching the passage as the prompt says. The real clauses read "Neither party may assign this Agreement...". User chose to fix the cause: `filter_contracts` now returns `quotes` (each matching clause's text from the graph, cut at a word to 300 characters, still verbatim); spec 5 and the prompt updated. Edges (party, law) hold no text, so those matches still need a fetch; Task 5 drops any quote not in a tool result. Second real run: the four quotes are the real clause text, but one copy came back with a word added ("no such consent will not be required" for "will be required"), which flips its meaning: Task 5 is needed even with the text at hand. The LLM also quoted the full 300 characters despite "one sentence or less"; to watch at Task 10.
- [ ] **Step 4: Commit** `feat(agent): agent loop with a structured answer`

### Task 5: Source check

**Files:**
- Create: `src/contract_graphrag/agent/sources.py`
- Test: `tests/unit/test_agent_sources.py`

**Interfaces:**
- Produces: `check_sources(sources, tool_results) -> tuple[list[Source], list[str]]` (kept with `doc_id` filled; dropped with the reason).

- [x] **Step 1: Failing tests:** a real quote kept with its `doc_id`; a paraphrase dropped; a quote from another chunk dropped; spacing and line breaks ignored (as phase 2).
- [x] **Step 2:** Implement (reuse the phase 2 text normalization); PASS.
- [x] **Review:** Review Focus 1 and 2 on examples. Done: 9 tests; on the sources of the real Task 4 runs, against the real filter_contracts answer, the three true quotes are kept with their doc_id and both the "will not be required" copy and the invented "Excite may not assign" are dropped. Passages are found by shape (any JSON object with `chunk_id` and `text`), so search chunks, contract clauses and filter quotes all count.
- [ ] **Step 3: Commit** `feat(agent): every source is checked against the tool results`

### Task 6: Conversation memory in Postgres

**Files:**
- Modify: `src/contract_graphrag/agent/agent.py`
- Test: `tests/integration/test_agent_memory.py`

- [x] **Step 1:** `PostgresSaver` from `POSTGRES_URL`, tables created once (`setup()`).
- [x] **Step 2:** Integration test (paid, about US$ 0.04): two questions in one `thread_id`, the second only makes sense with the first; then the second alone in a new `thread_id`. Changed: the tests run on the real Postgres with the scripted LLM (no cost), and add a restart (a new connection still finds the conversation); the real LLM's follow-up is Review Focus 4 at Task 10. `tests/fake_llm.py` moved up to `tests/` (`pythonpath`) so unit and integration tests share it.
- [x] **Review:** open the checkpoint tables in Postgres and show what is saved per step. Found: (1) the Postgres volume, created in phase 1, kept an older password: `POSTGRES_PASSWORD` only applies when the volume is first created, so the user reset it with `ALTER USER`. (2) The checkpoint saves our `FinalAnswer`; LangGraph warned it will refuse to load unlisted classes in a future version, so `open_checkpointer` lists `FinalAnswer` and `Source` (`allowed_msgpack_modules`), with a test. Two questions saved 12 checkpoints (as counted in the step-by-step run).
- [ ] **Step 3: Commit** `feat(agent): conversation memory in Postgres`

### Task 7: Step and time limits

- [x] **Step 1: Failing unit test:** a fake model that never stops → `AgentLimitError` after 12 steps; a slow tool → `AgentLimitError` after the timeout (set low in the test).
- [x] **Step 2:** `recursion_limit` from settings; the timeout around the call. Changed: `invoke` cannot be stopped from outside (a thread cannot be killed, and `ainvoke` would need the async Postgres checkpointer), so `ask` runs `stream()` and checks the clock after every step; one step is bounded by the LLM call's own `timeout`. `agent_timeout_s` is now a float.
- [x] **Review:** Review Focus 5. Measured with the scripted LLM: with 12 steps, 4 tool rounds made one at a time fit and the 5th stops (the prompt asks for independent calls in one step). A stop can leave the saved conversation ending in a tool call with no answer; a test shows the next question of the thread still answers (Deep Agents' PatchToolCalls repairs it).
- [ ] **Step 3: Commit** `feat(agent): step and time limits`

### Task 8: The API

**Files:**
- Create: `src/contract_graphrag/api/__init__.py`, `src/contract_graphrag/api/app.py`
- Test: `tests/unit/test_api.py` (FastAPI `TestClient`, fake agent and fake health checks)

- [x] **Step 1: Failing tests:** `POST /ask` 200 shape (spec 6.2), new `thread_id` when absent; `422` on empty question; `504` on `AgentLimitError`; `503` when a service is down; `500` with no detail on any other error; `409` when a question arrives for a `thread_id` that is still answering (added at Task 2: two runs on one thread would each save over the other's memory); `GET /health` 200 / 503 per service.
- [x] **Step 2:** Implement: clients and agent created once at startup (lifespan); `/ask` runs the agent, checks the sources, answers.
- [x] **Step 3:** Run it: `uv run uvicorn contract_graphrag.api.app:app` and one `curl`.
- [x] **Review:** Swagger at `/docs`; Review Focus 6 by stopping Neo4j. Done: 13 tests (11 API, 2 for the new `OpenArchClient.ping`, the OpenArch health probe). A real question took 7.5 s: 200, 17 sources kept, 1 dropped (its quote was not word for word in the clause). With Neo4j stopped, `/health` gave 503 naming `neo4j` and `/ask` gave 503; after restarting it, 200. Found: FastAPI's `TestClient` runs the lifespan only inside `with`, so the given services are set on `app.state` at once and the lifespan opens only the real ones. The 409 lock lives in one process; several API workers would need a shared lock. Spec 6.4 now lists the 409.
- [ ] **Step 4: Commit** `feat(api): POST /ask and GET /health`

### Task 9: LangSmith traces

- [x] **Step 1:** The user creates a free LangSmith account and puts the key in `.env` (Claude never sees the value).
- [x] **Step 2:** One question; open the trace and check that the tool path is visible.
- [x] **Review:** read a trace together. Done: "Which contracts are governed by the laws of Delaware?" gave one trace, 6.4 s, 3,392 tokens, the path `model → tools (filter_contracts) → model`; LangSmith groups the traces by `thread_id` on its own. Found: (1) the LangSmith library reads the process environment and our `Settings` does not export `.env`, so the API is started with `uvicorn --env-file .env` (no tracing code, D6 holds); the README says so. (2) Each LLM call resends the whole conversation, the four tool definitions and the answer format; the call's Input in LangSmith shows exactly that. (3) A filter by law only returns `chunk_ids` and no `quotes`, the agent did not fetch the text before citing and quoted the bare word "Delaware": both sources were dropped and the answer said so. To look at in Task 10 (prompt, or a short text for law-only matches).
- [ ] **Step 3: Commit** (docs only if anything changed) `docs: LangSmith tracing`

### Task 10: Done-when run

**Files:**
- Create: `scripts/ask_examples.sh` (the `curl` calls) and `docs/evaluation/phase-5-answers.md`

- [x] **Step 1:** The four questions of spec 5.2 plus Review Focus 1, 3 and 4, through `curl` (paid, about US$ 0.15 in all). Report: question, tool path, answer, sources, kept/dropped sources, time, trace link. Deviation: `scripts/ask_examples.py` instead of a `.sh`: it sends the same `POST /ask` and reads each trace from LangSmith, because the tool path and the dropped sources are not in the API answer (spec 6.2). Trace links left out of the report: they open only in the owner's LangSmith account. Run three times (about US$ 0.45 in all).
- [x] **Review:** read the answers; anything wrong becomes a finding with a test. Found on the first run (8 sources dropped in 3 of 9 questions): (1) a filter by law or party only gave chunk_ids and no text, and the agent quoted a bare "Delaware", "New York" or "Sponsorship Agreement". Fixed: at load, each GOVERNED_BY and PARTY_TO edge keeps the sentence of its chunk that names the law or the party (`graph/evidence.py`; a governing-law sentence first, short law names such as "PRC" tried too; 83 of 83 edges), and filter_contracts returns them in `quotes`. Two edges keep weak evidence because the phase 2 extraction read the law from it: one California law from a venue sentence, two Chinese contracts from "organized under the laws of". (2) Asked about "Exite", the agent searched "Excite, Inc." but answered "Exite, Inc.": a prompt rule now says to write names as the tools do. (3) Questions 3 and 4 took shorter paths than spec 5.2 (no get_contract_details or get_graph_context) when the text they had was enough; the paths are typical, not required. (4) The script read some traces before they were complete; it now waits for one LLM call more than tool steps. Final run: 0 to 1 source dropped per question (a quote shortened with "..." is not word for word, as it should be). Then fixed: question 1 cited the user-data clause of the CyberShop contract, not the Vitamin Shoppe one, and its answer was wrong ("joint property" is the CyberShop wording; Vitamin Shoppe's says "User Data will be owned by Client"). The two Excite sponsorships share most of their text, and the source check proves a quote is in its chunk, not that the chunk belongs to the contract the question names. A prompt rule now says: for a named contract, get its doc_id with filter_contracts (party only), then search_chunks with that doc_id. Three runs after the fix: the right answer from the right contract each time (one run first tried guessed clause categories, then followed the rule). The report above still shows the old answer to question 1; it is run again at Task 11, after the review.
- [x] **Step 2: Commit** `docs: phase 5 answers on the example questions`

### Task 11: Review, README, PR

**Figures (noted at Task 9):** the README has no phase 5 figure yet. Main figure: the flow question → agent (LLM ⇄ 4 tools) → source check → answer, with a real question and answer from Task 10 and the 409 in the errors. Detail links under it: the agent graph and where each part is written, and one conversation step by step (what each checkpoint saves); drafts in `notes/figuras/` (`agent_graph_en`, `agent_run_en`), without the Task labels. The OpenArch box of `architecture.svg` said "vector search"; fixed to "hybrid search" at Task 9.

- [x] Full test suite; reviewer subagent with only the branch and the goal; findings to the user. Done: 273 unit and 38 integration tests passed. The reviewer reproduced 9 findings (0 critical, 3 important, 6 minor); the user had 1-8 fixed, each with a test: (1) one hung LLM call lasted three times the 60 s limit (the OpenAI client retries twice) and came back as 503: the chat model and the embeddings client now have no retry and the limit as timeout, and an OpenAI timeout is 504; (2) after a Postgres restart the API stayed at 503 until it was restarted: the checkpointer uses a connection pool that replaces a broken connection (`psycopg-pool`, already installed with `langgraph-checkpoint-postgres`, now declared); (3) the report showed the old answer to question 1: rerun below; (4) a final answer that arrived just after the deadline gave 504 while the thread kept it: a late final answer is kept; (5) a follow-up citing a tool result of an earlier question was dropped, though the prompt allows it: sources are checked against the whole thread's tool results (this changes D4's "of this turn"); (6) a question of spaces only ran the agent: stripped first, so 422; (7) a quote of one word ("Delaware", "of") was kept: quotes need at least 3 words; (8) `short_quote` gave back the whole text when the first 300 characters held no space: cut at 300. Left for phase 7: (9) with Postgres down at startup the API does not start; spec 6.3 now says so (Kubernetes restarts it). Still open: Neo4j queries have no time limit of their own; the deadline is checked after the tool step. Overfitting check (asked by the user): the prompt rules of Task 10 were found and tested on the same questions that measure the agent, so three held-out questions were added to the report, asked only after the fixes. The first final run showed the named-contract prompt rule is fragile: question 1 and the held-out NetGrocer question added a guessed clause type to the first filter, got count 0 and answered that the contract did not exist. Fixed in the tool, not the prompt: an empty filter on a known party now returns a hint listing that party's contracts (`filter_contracts`, two integration tests); after it both found their contract. Known limit: "Which parties have an exclusivity obligation?" covers only Excite of the nine bound parties, because `side` needs a party, so no call lists who is bound across contracts; left for phase 6. The report script now waits for the trace's final answer, keeps quotes on one line, and saves the answers (`data/interim/phase5_answers.json`) so `--retrace` rebuilds the report for free. The final report run cost about US$ 0.20; phase 5 used about US$ 1.05 of API calls in all, about US$ 1.20 with the last integration test run.
- [x] README: phase 5 status and "How phase 5 works" with one figure (question → agent loop → tools → checked sources → answer). Done: `docs/agent-pipeline.svg` on the real run of question 1, with the agent graph and one conversation as linked detail figures; the phases figure now marks phases 3 to 5 done.
- [ ] PR text in English; the user merges.
