# Phase 4: Graph to Tools — Implementation Plan

> Tasks are done one at a time, in order. Each ends with a **Review** step that is checked before the next task starts. Steps use checkboxes (`- [ ]`) to track progress. Claude writes all code and tests; each piece is explained before moving on (dev-com-lucca plugin: `modo-dev` + `professor`).

**Goal:** The four agent tools of spec section 5 as plain Python functions, each with the description the LLM will read, returning short JSON-ready answers from Neo4j (tools 2-4) and OpenArch (tool 1).

**Architecture:** A new `tools/` package. Each tool is a function whose docstring is its description and whose type hints are its parameters, so phase 5 can wrap it with LangChain's `@tool` without changes. Input checks (party names, clause categories, dates, `doc_id`) are pure Python and unit tested. Each graph tool runs fixed Cypher with parameters; the LLM never writes Cypher. Integration tests load a small known graph (Vitamin Shoppe plus one hand-written second contract) into the Docker Compose Neo4j under a random prefix, as the phase 3 tests do.

**Tech Stack:** Python 3.12, uv, Pydantic v2, `neo4j` driver, OpenArch client (phase 1), pytest. No new dependency.

**Spec:** `docs/spec.md` (sections 5, 8.1, 9 phase 4)

## Global Constraints

- Done when (spec 9, phase 4): "Each tool returns the shapes shown in section 5 on the fixture and on the full graph".
- Signatures exactly as spec 5: `search_chunks(query, k=5, doc_id=None)`, `get_graph_context(chunk_ids, hops=2)`, `filter_contracts(party=None, clause_category=None, side=None, jurisdiction=None, expires_before=None, expires_after=None, limit=20)`, `get_contract_details(doc_id)`. Clients and the driver are keyword-only arguments after `*`, like `search_chunks` today; they are not shown to the LLM.
- Tool design rules (spec 5.3): each description says when to use the tool and when not to; responses are short; every response carries `chunk_id`s; errors are readable and list the valid values.
- Cypher text is fixed; data only travels as parameters. A value from the LLM never becomes Cypher text.
- No LLM calls in this phase. `search_chunks` embeds the question (OpenAI embeddings, a fraction of a cent per run); its integration test runs only after saying so.
- Unit tests offline; anything needing Neo4j, OpenArch or OpenAI is marked `integration`.
- Repository in English only; personal notes in `notes/` (gitignored).

## Review Focus

1. The LLM writes a party the way a person would ("excite", "Excite Inc", "Vitamin Shoppe"). Expected: it finds the node; a name that matches nothing returns the closest known names, not an empty list (Task 1, 4).
2. A wrong value: `clause_category="non compete"`, `side="BINDS"` without `party`, `hops=5`, `doc_id="x' OR 1=1"`. Expected: a readable error naming the valid values; nothing reaches Neo4j (Task 1).
3. A filter that matches many contracts. Expected: the exact `count`, but at most `limit` items in the list (Task 4).
4. A contract with a null `expiration_date` (Vitamin Shoppe: term ends after ad impressions). Expected: it is not returned by `expires_before` / `expires_after`, and the description says so (Task 4).
5. `get_graph_context` on a chunk that holds no extracted fact. Expected: the chunk is listed in `chunks_without_facts` with a hint to call `get_contract_details` with the `doc_id` from `search_chunks`, never dropped in silence (Task 5). Changed at Task 5: the graph only knows a chunk id that some fact points to, and a `uuid5` chunk id cannot be turned back into its contract, so the first version of this point could not be built (user chose this option over a `doc_ids` parameter or `Chunk` nodes).

## Decisions taken before Task 1 (proposed; the user confirms at the plan review)

- **D1. Plain functions in phase 4, LangChain in phase 5.** The docstring is the description and the type hints become the JSON Schema when phase 5 applies `@tool`. Phase 4 stays testable without any LLM package.
- **D2. Return types.** Each tool returns a Pydantic model; `model_dump(mode="json")` is exactly what the LLM will receive. Fields follow the "Returns" column of spec 5.
- **D3. Errors.** Bad input raises `ToolInputError` (a `ValueError`) with a message written for the LLM, e.g. `Unknown clause_category 'non compete'. Valid values: Non-Compete, ...`. Phase 5 turns it into the tool's text answer so the agent can retry.
- **D4. Party and jurisdiction matching in Python.** The graph has about 60 parties. The tool reads all party names and aliases once per call, compares them with `party_key` (phase 3), and passes exact names to Cypher. Jurisdictions go through `jurisdiction_name`. No match: `ToolInputError` with the three closest names (`difflib`).
- **D5. `hops` is 1 or 2.** Cypher cannot take the length of a variable path as a parameter, so there is one fixed query per value. Output capped at 40 statements, each one line, e.g. `Excite, Inc. -BINDS-> Anti-Assignment clause (Sponsorship Agreement) [chunk_id]`.
- **D6. Test graph.** The Vitamin Shoppe fixture alone has one contract, so counts across contracts cannot be tested. Add `tests/fixtures/second_contract.json`: a hand-written contract that shares Excite, is governed by New York and has a known expiration date. Both are loaded with a random prefix and a random UUID as `doc_id` (real `doc_id`s are OpenArch UUIDs, and the tools check that), and deleted after the test. The spec's "Neo4j test container" is the CI service container of phase 7; locally the Compose Neo4j is used, as in phase 3.
- **D7. Hybrid search.** Spec 5 says OpenArch runs a hybrid query (vector plus full text); `search_chunks` today is vector only. Task 6 starts by checking OpenArch for a hybrid query. If there is none, the tool stays vector only and spec 5 is corrected.

---

### Task 1: Input checks for the tools

**Files:**
- Create: `src/contract_graphrag/tools/__init__.py`, `src/contract_graphrag/tools/inputs.py`
- Test: `tests/unit/test_tool_inputs.py`

**Interfaces:**
- Produces: `ToolInputError`; `check_doc_id(doc_id) -> str`; `check_clause_category(text) -> str` (case and spaces ignored: `"anti assignment"` → `"Anti-Assignment"`); `match_party(text, known: dict[str, list[str]]) -> str` (D4; `known` maps node name to aliases); `match_jurisdiction(text, known: list[str]) -> str`; `check_side(side, party)`, `check_limit(limit)` (1-50), `check_date(text, field)` (ISO text). Changed at Task 1: three small checks instead of one `check_filters`, so each error names its own argument.

- [x] **Step 1: Write the failing tests:** one per Review Focus case 1 and 2, plus `test_close_names_in_error` (`"Exite"` → error lists `Excite, Inc.`).
- [x] **Step 2: Run them** `uv run pytest tests/unit/test_tool_inputs.py -v` → FAIL (import error).
- [x] **Step 3: Implement** `inputs.py`.
- [x] **Step 4: Run them** → PASS; full `uv run pytest` green.
- [x] **Review:** show the error text the LLM would read for each bad input. Done: 19 tests; a name ending in "Inc." produced "Inc.." in the error, so the names now go last with no period after them.
- [x] **Step 5: Commit** `feat(tools): input checks with readable errors`

### Task 2: Test graph for the tools

**Files:**
- Create: `tests/fixtures/second_contract.json`, `tests/integration/conftest.py`
- Modify: `tests/integration/test_neo4j_load.py` (its prefix helper moves to `conftest.py`)

**Interfaces:**
- Produces: fixture `tool_graph` → loads both contracts (D6) and yields their prefixed names and UUIDs; deletes them after.

- [x] **Step 1:** Write `second_contract.json` by hand; it must pass `ContractGraph` validation (unit test `test_second_contract_fixture_is_valid`).
- [x] **Step 2:** Move the prefix helper, add the `tool_graph` fixture; the phase 3 integration tests still pass (`uv run pytest -m integration tests/integration/test_neo4j_load.py`).
- [x] **Review:** draw the test graph (two contracts, shared Excite node) and list the answers each later test expects. Done. Changed at Task 2: chunk ids are prefixed too (the real Vitamin Shoppe contract in Neo4j has the same chunk ids, and `get_graph_context` looks chunks up); a contract with a UUID `doc_id` gets a `test_prefix` property so the cleanup finds it; `tests/integration/test_tool_graph.py` checks the shared Excite node and one law per contract. After the run: 0 test nodes left, 30 real contracts untouched.
- [x] **Step 3: Commit** `test(tools): two-contract test graph`

### Task 3: `get_contract_details(doc_id)`

**Files:**
- Create: `src/contract_graphrag/tools/graph_tools.py`
- Test: `tests/integration/test_graph_tools.py`

- [x] **Step 1: Failing test:** Vitamin Shoppe details hold its properties, 2 parties with roles, 4 clauses with category, quote, `chunk_id` and who each binds or benefits, the jurisdiction, and empty amendment lists. Unknown UUID → `ToolInputError`.
- [x] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [x] **Review:** the Cypher line by line, and the JSON the LLM would read (size in characters). Done: 5 tests; first run failed with `Field required` because Neo4j stores no null properties (the key is missing), fixed with `= None` defaults. A real 8-clause contract (CyberShop sponsorship) is 4,444 characters.
- [x] **Step 5: Commit** `feat(tools): get_contract_details`

### Task 4: `filter_contracts(...)`

- [x] **Step 1: Failing tests:** `party="excite"` → count 2; `party="Excite", clause_category="Anti-Assignment", side="BINDS"` → count per fixture; `jurisdiction="NY"` → the second contract; `expires_before` skips the null date; `limit=1` with 2 matches → count 2, one item; each item carries the `chunk_id` of the matching clause.
- [x] **Step 2: Run** → FAIL. **Step 3: Implement** (one query; filters that are `None` are switched off inside the Cypher with `$x IS NULL OR ...`). **Step 4: Run** → PASS.
- [x] **Review:** the Cypher, and why `count` and the list come from the same query. Done: 7 tests. Changed at Task 4: items carry `counterparties` (a list: a contract can have more than two parties) and `clause_chunk_ids` (a list: one contract can hold several matching clauses) instead of one counterparty and one `chunk_id`. Real graph: Excite is bound by an anti-assignment clause in 4 contracts (893 characters).
- [x] **Step 5: Commit** `feat(tools): filter_contracts`

### Task 5: `get_graph_context(chunk_ids, hops=2)`

- [x] **Step 1: Failing tests:** the License Grant chunk with `hops=1` → its BINDS/BENEFITS statements; with `hops=2` → also the contract, the parties and California; a chunk with no fact → listed in `chunks_without_facts` with the hint (Review Focus 5); more than 40 statements → cut at 40 and the answer says so; `hops=3` → `ToolInputError`.
- [x] **Step 2: Run** → FAIL. **Step 3: Implement** (D5). **Step 4: Run** → PASS.
- [x] **Review:** a before/after view: the chunk text alone vs the chunk plus the graph statements. Done: 4 integration tests + 2 unit tests (`check_hops`, `check_chunk_ids`, max 20 ids). Hop 2 follows only PARTY_TO, GOVERNED_BY, AMENDS and HAS_CLAUSE: through BINDS/BENEFITS, a party like Excite would pull in every clause of every contract it signed. A contract reads as `Contract 'title' (doc_id ...)`, because many contracts share a title. Real graph, Vitamin Shoppe License Grant chunk: 9 statements at hop 1, 21 at hop 2 (law from another chunk, Excite's 4 contracts), 3,171 characters.
- [x] **Step 5: Commit** `feat(tools): get_graph_context`

### Task 6: `search_chunks` as a tool

**Files:**
- Create: `src/contract_graphrag/tools/text_tools.py` (thin wrapper over `retrieval/search.py`)

- [x] **Step 1: Check OpenArch for a hybrid query** (D7) and report what exists before coding. Done: no endpoint says "hybrid", but `POST /api/query/embeddings` takes `chunkFTS` (words to search in the chunk text). Measured: it is not a filter (a word found nowhere still returns k hits) but a fusion of the vector and full-text rankings, Reciprocal Rank Fusion with k=60 (scores 0.0328 = 2/61, 0.0164 = 1/61). Spec 5 stays as written; the user chose hybrid on every search, with the question as `chunkFTS`.
- [x] **Step 2: Failing test:** the response model holds `text`, `chunk_id`, `doc_id`, `score`; a bad `doc_id` → `ToolInputError` (unit, OpenArch mocked); one integration run on the Vitamin Shoppe contract (cost said first).
- [x] **Step 3: Implement**, **Step 4: Run** → PASS.
- [x] **Review:** the hybrid finding and, if the spec changes, the new sentence. Done. Found while testing: with a doc filter and a small limit the search goes wrong, even vector only (limit 3 returned no "user data" chunk of the Vitamin Shoppe contract, limit 5 returned three): OpenArch's vector search is approximate and filters after it. `search_chunks` now asks for max(4·k, 20) candidates and keeps k (oversampling); limit 10 and 20 gave the same top 3. Open for phase 6: without a doc filter, the full-text side ranks chunks that only name "Vitamin Shoppe" above the one about user data.
- [x] **Step 5: Commit** `feat(tools): search_chunks tool`

### Task 7: The descriptions the LLM reads

- [x] **Step 1: Failing unit test** `test_every_tool_description`: each of the four docstrings says when to use and when not to, names every parameter, and is under 120 words. Changed at Task 7: 160 words, because `filter_contracts` has seven parameters to explain (it came out at 132; the others 69 to 112).
- [x] **Step 2:** Write the four descriptions (Anthropic, "Writing effective tools for agents"); export `TOOLS` in `tools/__init__.py`.
- [x] **Review:** read the four descriptions side by side, as the LLM will, and check the paths of spec 5.2 are clear from them alone.
- [x] **Step 3: Commit** `docs(tools): descriptions for the agent`

### Task 8: Run on the full graph

- [x] **Step 1:** `uv run python -m contract_graphrag.tools.check` calls each tool on the real graph (30 contracts) with the inputs of the spec 5.2 questions and prints each answer's shape and size.
- [x] **Step 2:** Save the output in `docs/evaluation/phase-4-tools.md`.
- [x] **Review:** the done-when check: every tool returns the spec 5 shape on the full graph. Done: 9 calls over the four paths of spec 5.2, 0 shape problems (`shape_problems` unit tested). Sizes: 400 to 6,879 characters per answer; the largest are `search_chunks` with k=5 (full chunk text) and `get_graph_context` with hops=2 on 5 chunks, about 1,700 tokens each, worth watching in phase 5.
- [x] **Step 3: Commit** `feat(tools): full-graph check`

### Task 9: Review and PR

- [x] All tests pass (unit and integration, output pasted). The two paid integration tests of phases 1-2 (`test_extract_vitamin`, `test_ingest`) were not run: phase 4 does not change the code they cover.
- [x] Reviewer subagent reads the branch diff against `main` with only this goal; findings to the user, accepted ones fixed with a test each and written back here. Five findings, all reproduced, all fixed (user's choice):
  1. (important) `filter_contracts` answered with no chunk id when no clause filter was given, and the Task 8 check missed it because it searched the JSON text for "chunk_id", which the field name `clause_chunk_ids` contains. Fix: the field is now `chunk_ids`, the chunks that prove the match (matching clauses; else the party's PARTY_TO and the law's GOVERNED_BY facts; with a date filter only, the header chunk); the check looks at values. Tests: three integration, one unit.
  2. (important) `search_chunks` had no integration test. Fix: `tests/integration/test_search_tool.py` on the Vitamin Shoppe contract (one embedding per run).
  3. (minor) Hop 2 stepped from the law node and pulled in every contract under that law, ahead of the contract's own parties. Fix: hop 2 never steps from a Jurisdiction. Test with a third contract under the same law.
  4. (minor) Wrong types (`"5"`, `True`, `None`, one chunk id as text) gave Python errors or a list of letters. Fix: type checks with readable errors; 11 unit tests.
  5. (minor) Spec 5 still said "counterparty" and one `chunk_id`; commit steps unchecked; a docstring said "all 30 contracts". Fixed.
- [x] README: phase 4 status and a figure of the four tools and where each starts.
- [ ] PR text in English; the user merges.
