# Phase 3: Facts to Graph — Implementation Plan

> Tasks are done one at a time, in order. Each ends with a **Review** step that is checked before the next task starts. Steps use checkboxes (`- [ ]`) to track progress. Claude writes all code and tests; each piece is explained before moving on (dev-com-lucca plugin: `modo-dev` + `professor`).

**Goal:** Load the graphs of the 30 contracts into Neo4j as one connected graph (the same company or law is one node across contracts), and measure the extraction against the CUAD annotations.

**Architecture:** Phase 2 writes one `ContractGraph` per contract to `data/interim/facts/`. Phase 3 adds a load step: read all graphs, normalize party and jurisdiction names across contracts, swap each contract's placeholder `doc_id` for its OpenArch document id, add `AMENDS` edges, then write to Neo4j with uniqueness constraints and `MERGE`, so a rerun updates instead of duplicating. A separate evaluation script compares the graphs with `master_clauses.csv` and writes a report.

**Tech Stack:** Python 3.12, uv, Pydantic v2, official `neo4j` Python driver (new dependency), Neo4j 5 from `infra/docker-compose.yml`, pytest.

**Spec:** `docs/spec.md` (sections 4, 8.1, 8.3 measurement 1, 9 phase 3)

## Global Constraints

- Done when (spec 9, phase 3): "Graph loaded; precision and recall per field reported; duplicate rate known".
- Node keys and constraints exactly as spec 4.2: `Contract.doc_id`, `Party.name`, `Clause.clause_id`, `Jurisdiction.name`, each with a Neo4j uniqueness constraint. Neo4j enforces only these; triples stay enforced by `ContractGraph` (spec 4.4).
- Nothing reaches Neo4j without passing `ContractGraph` validation again after normalization.
- Every relationship keeps its `chunk_id`; `PARTY_TO` keeps `role` (spec 4.3, 4.5 #7, #9).
- Relationship types are never built from data into Cypher text: one fixed query per type from `RelationshipType`.
- `Contract.doc_id` in Neo4j is the OpenArch document id (spec 4.2), the same id `search_chunks` filters by.
- Neo4j settings from `.env`: `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` (already in `.env.example`). No password in code or Git.
- Paid LLM calls (the 29 missing extractions, about US$ 2.20) run only after the user says yes.
- Unit tests offline; anything needing Neo4j, OpenArch or OpenAI is marked `integration`.
- Repository in English only; personal notes in `notes/` (gitignored).

## Review Focus

1. The same company written differently across contracts ("Excite, Inc." / "EXCITE INC" / "Excite Inc"). Expected: one `Party` node; the other spellings kept in `aliases` (Task 1).
2. Two different companies whose names differ only by a legal suffix are rare but real ("Federated Securities Corp." vs "Federated Investors, Inc."). Expected: only the suffix and punctuation are ignored, never a word, so they stay two nodes and show up as candidates in the duplicate report (Tasks 1, 7).
3. Loading the same contract twice, or after re-extracting it with fewer clauses. Expected: same node and edge counts after the second load; clauses the new extraction no longer has are gone (Task 3).
4. A contract whose OpenArch document is missing (OpenArch reset, phase 1 not run). Expected: the load stops before writing anything and names the contract (Task 4).
5. A CUAD answer that is empty, or a date written as "9/23/98" vs "1998-09-23". Expected: an empty answer is "no fact" (counts for precision, not recall); dates compare as dates (Task 6).

## Decisions taken before Task 1 (proposed; the user confirms at the plan review)

- **D1. Canonical party name.** Parties match on a key: lower case, punctuation dropped, a trailing legal suffix dropped (`inc`, `incorporated`, `corp`, `corporation`, `co`, `company`, `llc`, `ltd`, `limited`, `lp`, `plc`). The node `name` is the spelling seen most often in that group (ties: first in contract-file order); the other spellings go to `aliases`. In-contract aliases like "Client" are not copied to the shared node: they mean a different party in each contract (spec 4.5 #8) and `build.py` already resolved them.
- **D2. Jurisdiction name.** Drop "the laws of", "the State of", "the Commonwealth of", "State of"; map the 50 US state abbreviations ("NY" → "New York"); otherwise keep the text with collapsed spaces in title case.
- **D3. `AMENDS` from file names.** CUAD names amendments after their base agreement (`..._AMENDMENT`, `..._SECONDAMENDMENT`). The load links every amendment to its base agreement: `X_AMENDMENT -AMENDS-> X` and `X_SECONDAMENDMENT -AMENDS-> X` (spec 4.3: "Federated Second Amendment amends the Services Agreement"; corrected from a chain at Task 2). `_POWEROF` (power of attorney) is not an amendment. No LLM; `chunk_id` of the edge is the newer contract's first chunk.
- **D4. Duplicate rate.** After the load: Party pairs whose keys are close (`difflib.SequenceMatcher` ratio ≥ 0.85, or one key contains the other) are duplicate candidates. Rate = parties in a candidate pair / all parties. The pairs are listed in the report for a human verdict.
- **D5. Where measurement 1 is recorded.** Spec 8.3 says LangSmith. LangSmith arrives with the agent (measurements 2 and 3); this phase writes the report to `docs/evaluation/phase-3-extraction.md` (committed) and `data/interim/evaluation.json`.

---

### Task 1: Name normalization across contracts

**Files:**
- Create: `src/contract_graphrag/graph/__init__.py`, `src/contract_graphrag/graph/normalize.py`
- Test: `tests/unit/test_normalize.py`

**Interfaces:**
- Consumes: `ContractGraph`, `PartyNode`, `JurisdictionNode`, `Relationship` from `extraction/schema.py`
- Produces:
  - `party_key(name: str) -> str` (D1)
  - `jurisdiction_name(text: str) -> str` (D2)
  - `normalize_graphs(graphs: dict[str, ContractGraph]) -> dict[str, ContractGraph]`: keyed by `contract_key`, same order; party and jurisdiction names replaced by their canonical form in nodes **and** in relationship `source`/`target`; each result re-validated as `ContractGraph`

- [x] **Step 1: Write the failing tests:** `test_party_key_ignores_case_punctuation_and_suffix` (`"Excite, Inc."`, `"EXCITE INC"`, `"Excite Inc"` → `"excite"`); `test_party_key_keeps_every_word` (`"Federated Securities Corp."` ≠ `"Federated Investors, Inc."`); `test_jurisdiction_name` (`"the laws of the State of New York"`, `"NY"`, `"New York"` → `"New York"`; `"England and Wales"` unchanged); `test_one_party_across_two_contracts` (two graphs with `"Excite, Inc."` ×2 and `"EXCITE INC"` ×1 → name `"Excite, Inc."`, aliases `["EXCITE INC"]`, edges point to the new name); `test_in_contract_aliases_are_not_shared` (`"Client"` alias absent from the output node); `test_vitamin_fixture_is_unchanged_in_counts` (`tests/fixtures/vitamin_shoppe_expected.json` normalized alone keeps `counts()`).
- [x] **Step 2: Run them** `uv run pytest tests/unit/test_normalize.py -v` → FAIL (import error).
- [x] **Step 3: Implement** `normalize.py`.
- [x] **Step 4: Run them** → PASS; full `uv run pytest` green.
- [x] **Review:** show the before/after names on the Vitamin Shoppe graph and one two-contract example. Done: Vitamin keeps its 2 parties and California; in-contract aliases ("Excite", "Client") leave the shared node and stay in the PARTY_TO role; "Federated Securities Corp." and "Federated Investors, Inc." stay apart.
- [x] **Step 5: Commit** `feat(graph): normalize party and jurisdiction names across contracts`

### Task 2: `AMENDS` edges from file names

**Files:**
- Create: `src/contract_graphrag/graph/amends.py`
- Test: `tests/unit/test_amends.py`

**Interfaces:**
- Produces: `amendment_links(contract_keys: list[str]) -> list[tuple[str, str]]`, pairs `(newer_key, amended_key)` (D3)

- [x] **Step 1: Write the failing tests:** `test_federated_chain` (the four real Federated keys → `[(…_AMENDMENT, base), (…_SECONDAMENDMENT, base)]`); `test_power_of_attorney_is_not_an_amendment`; `test_amendment_without_its_base_is_skipped` (no base key in the list → no pair).
- [x] **Step 2: Run them** → FAIL.
- [x] **Step 3: Implement** `amends.py`.
- [x] **Step 4: Run them** → PASS.
- [x] **Review:** run it on the 30 real file names and show the pairs. Done: exactly the two Federated amendments point to the Services Agreement; _POWEROF is left out.
- [x] **Step 5: Commit** `feat(graph): AMENDS links between CUAD amendments`

### Task 3: Neo4j load with constraints and MERGE

**Files:**
- Create: `src/contract_graphrag/graph/neo4j_load.py`
- Modify: `src/contract_graphrag/config.py` (add `neo4j_uri: str = "bolt://localhost:7687"`, `neo4j_user: str = "neo4j"`, `neo4j_password: SecretStr`), `pyproject.toml` (`uv add neo4j`)
- Test: `tests/unit/test_neo4j_rows.py`, `tests/integration/test_neo4j_load.py`

**Interfaces:**
- Consumes: `ContractGraph`
- Produces:
  - `CONSTRAINTS: list[str]` (4 × `CREATE CONSTRAINT … IF NOT EXISTS … REQUIRE … IS UNIQUE`)
  - `graph_to_rows(graph: ContractGraph) -> dict[str, list[dict]]`: keys `"Contract"`, `"Party"`, `"Clause"`, `"Jurisdiction"` and each relationship type; values are plain dicts ready for `UNWIND $rows` (dates as ISO strings)
  - `create_constraints(driver) -> None`
  - `load_contract(driver, graph: ContractGraph) -> None`: in one transaction, delete the contract's `Clause` nodes and its outgoing edges, then `MERGE` nodes (`SET n += row`) and `MERGE` each edge by type (`SET r.chunk_id`, `r.role`); shared `Party`/`Jurisdiction` nodes are never deleted
  - `graph_counts(driver) -> dict[str, int]`: same keys as `ContractGraph.counts()`, read from Neo4j

- [x] **Step 1: Write the failing unit tests:** `test_rows_for_vitamin_fixture` (row counts equal `counts()`; `PARTY_TO` rows carry `role`; dates are `"1998-09-23"` strings); `test_one_query_per_relationship_type` (the query table has exactly the 6 `RelationshipType` values and no query is built with an f-string from data).
- [x] **Step 2: Write the failing integration test** (`@pytest.mark.integration`, needs `docker compose up neo4j`): `test_load_twice_gives_same_counts` (load the fixture twice → `graph_counts` equals spec 4.6: 1/2/4/1 nodes, 23 relationships); `test_reload_with_fewer_clauses_removes_the_old_ones`.
- [x] **Step 3: Run them** → FAIL.
- [x] **Step 4: Implement** config fields, `uv add neo4j`, `neo4j_load.py`.
- [x] **Step 5: Run** `uv run pytest` and `uv run pytest -m integration tests/integration/test_neo4j_load.py` → PASS.
- [x] **Review:** open the Neo4j Browser (`http://localhost:7474`), run `MATCH (n)-[r]->(m) RETURN n, r, m` and look at the Vitamin Shoppe graph together; screenshot to `docs/images/`. Done: the extracted Vitamin graph shows 15 nodes and 52 relationships (11 clauses vs 4 in the ground truth: measured in Task 6); the screenshot moves to Task 7, with all 30 contracts. While starting Neo4j, the old `infra_neo4j-data` volume had been created with another password; it held no data and was recreated (with the user's yes).
- [x] **Step 6: Commit** (two commits: `build: add the neo4j driver`, then `feat(graph): load a contract graph into Neo4j with MERGE`)

### Task 4: Load command for all contracts

> Changed at the start of Task 4 (user OK): `AMENDS` edges are loaded in a separate step after all contracts, because `load_contract` clears the clauses of every contract in the graph it gets (a stub base contract inside the amendment's graph would lose its clauses). OpenArch names come from the real PDF file names (`select_subset`), since CUAD mixes `.pdf` and `.PDF`. `--reset` empties Neo4j first, for a clean full reload.

**Files:**
- Create: `src/contract_graphrag/graph/load.py` (CLI: `uv run python -m contract_graphrag.graph.load [--only TEXT] [--reset]`)
- Modify: `src/contract_graphrag/graph/neo4j_load.py` (`load_amends`, `reset_graph`)
- Test: `tests/unit/test_load.py`, `tests/integration/test_neo4j_load.py`

**Interfaces:**
- Consumes: `normalize_graphs` (Task 1), `amendment_links` (Task 2), `create_constraints`, `load_contract`, `graph_counts`, `REL_QUERIES` (Task 3), `OpenArchClient.find_child`, `document_name`, `ROOT_ID`, `CONTRACTS_FOLDER`, `select_subset`, `CUAD_DIR`, `load_chunks`, `CHUNKS_DIR`, `FACTS_DIR`
- Produces:
  - `LoadError(Exception)`
  - `resolve_doc_ids(oa, pdf_names: dict[str, str]) -> dict[str, str]`: `contract_key` → OpenArch id, looked up as `document_name(pdf file name)` in the contracts folder; raises `LoadError` naming every missing contract
  - `prepare(graphs: dict[str, ContractGraph], doc_ids: dict[str, str]) -> list[ContractGraph]`: normalized, `doc_id` swapped in nodes and edges, each re-validated
  - `amends_relationships(contract_keys: list[str], doc_ids: dict[str, str], first_chunk_ids: dict[str, str]) -> list[Relationship]`: one `AMENDS` per `amendment_links` pair, OpenArch ids on both ends, `chunk_id` = the amendment's first chunk
  - `neo4j_load.load_amends(driver, rels: list[Relationship]) -> None` and `neo4j_load.reset_graph(driver) -> None`
  - `main()`: read `data/interim/facts/*.json`, resolve ids (all first: nothing is written if one is missing), prepare, optionally reset, create constraints, load each contract, then the `AMENDS` edges, print `graph_counts`

- [x] **Step 1: Write the failing tests** (fake OpenArch client): `test_missing_document_is_named_before_any_write`; `test_upper_case_pdf_extension_is_found`; `test_doc_id_is_swapped_in_nodes_and_edges`; `test_amends_relationships_use_openarch_ids`; integration `test_amends_edge_is_loaded`.
- [x] **Step 2: Run them** → FAIL.
- [x] **Step 3: Implement** `load.py`, `load_amends`, `reset_graph`.
- [x] **Step 4: Run them** → PASS; then with OpenArch and Neo4j up, `uv run python -m contract_graphrag.graph.load --only VITAMIN --reset` → counts of the extracted Vitamin graph.
- [x] **Review:** show the run output; in Neo4j, `MATCH (c:Contract) RETURN c.doc_id, c.title` returns the OpenArch id. Done: `--only VITAMIN --reset` loaded 1 contract, doc_id `461a7f79-...` (OpenArch), 15 nodes and 52 relationships.
- [x] **Step 5: Commit** `feat(graph): load command for the saved contract graphs`

### Task 5: Extract the 29 missing contracts

**Files:**
- Modify: `src/contract_graphrag/extraction/extract.py` (`--skip-existing`; also write `BuildReport` to `data/interim/reports/<contract>.json`, needed for the discard share in Task 6. A separate folder, changed at Task 5: the load reads every `.json` in `facts/` as a graph)
- Test: `tests/unit/test_extract.py`

- [x] **Step 1: Write the failing tests:** `test_skip_existing_keeps_only_contracts_without_a_graph`; `test_report_is_written_to_the_report_dir`.
- [x] **Step 2: Run them** → FAIL.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run them** → PASS.
- [x] **Step 5: Ask the user** (cost about 29 × US$ 0.075 ≈ US$ 2.20), then run `uv run python -m contract_graphrag.extraction.extract --skip-existing`. Vitamin Shoppe is re-run once without the flag to get its report file (US$ 0.075).
- [x] **Step 6:** `uv run python -m contract_graphrag.graph.load` (all 30).
- [x] **Review:** extraction summary (written / failed / tokens / cost); Neo4j counts; one cross-contract query (`MATCH (p:Party)-[:PARTY_TO]->(c) WITH p, count(c) AS n WHERE n > 1 RETURN p.name, n`) to see shared parties. Done: 6 contracts first failed with OpenAI 429 (no credit left) and were re-run after the user added credit; phase 3 extraction cost about US$ 2.30 in all. The first full load showed 9 contracts without parties (Task 5b) and China as three jurisdictions (Task 5c).
- [x] **Step 7: Commit** `feat(extraction): skip already extracted contracts and save the build report`

### Task 5b: Header from the preamble, not only chunk 0 (added after Task 5)

Found at the Task 5 review: 9 of 30 contracts got no party, because their chunk 0 is only a heading ("# EXHIBIT 10.1", 14 characters) and pass 1 read chunk 0 alone; pass 2 then dropped 589 BINDS/BENEFITS facts as "unknown party". Decided with the user: the preamble is the first chunks joined until they hold at least 300 characters (contracts whose chunk 0 already has 300 keep exactly the old behaviour); each party's quote is checked against the preamble chunks, and its PARTY_TO keeps the id of the chunk where the quote was found.

**Files:** Modify `src/contract_graphrag/extraction/build.py`, `src/contract_graphrag/extraction/extract.py`; Test `tests/unit/test_build.py`, `tests/unit/test_extract.py`

**Interfaces:**
- Produces: `build.preamble(chunks: list[dict], min_chars: int = 300) -> list[dict]`; `build_contract_graph` signature unchanged

- [x] **Step 1: Write the failing tests:** `test_preamble_joins_heading_chunks` (`"# EXHIBIT B"` + 284-character chunk + long chunk → first two); `test_preamble_is_chunk_0_when_long_enough`; `test_party_in_second_preamble_chunk_is_kept` (PARTY_TO `chunk_id` = that chunk); `test_header_reads_the_whole_preamble` (extract: header input holds chunk 1's text when chunk 0 is a heading).
- [x] **Step 2: Run them** → FAIL.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run them** → PASS; full suite green.
- [x] **Step 5: Ask the user** (cost ≈ US$ 0.60; the first run stopped after 3 of 9 contracts: OpenAI credits ran out), then delete the 9 graphs and run `extract --skip-existing` (only those 9 are missing).
- [x] **Review:** parties per contract after the rerun; `unknown_parties` totals before/after. Done (after adding OpenAI credit, 3 + 6 contracts): 0 contracts without a party (was 9), 3 with one party; `unknown_parties` 123 over all 30 (was 589 in the 9 alone); BINDS + BENEFITS 628 (was 443). The full load also showed "Stremick's" and "Stremicks" as two parties: `party_key` now deletes apostrophes (commit `fix(graph): ignore apostrophes when matching party names`).
- [x] **Step 6: Commit** `fix(extraction): read the contract header from the whole preamble`

### Task 5c: Jurisdiction names for China (added after Task 5)

Found at the Task 5 review: "PRC Laws", "People's Republic of China" and "Prc" became three Jurisdiction nodes.

- [x] **Step 1: Write the failing test:** extend `test_jurisdiction_name` (`"PRC Laws"`, `"Prc"`, `"the laws of the People's Republic of China"`, `"PRC"` → `"People's Republic of China"`; `"Delaware law"` → `"Delaware"`).
- [x] **Step 2: Implement** a short alias table and a trailing "law(s)" strip in `jurisdiction_name`.
- [x] **Step 3:** full suite green; `load --reset`; `MATCH (j:Jurisdiction) RETURN j.name`. Done: one "People's Republic of China" node, governing 4 contracts; 8 jurisdictions in all.
- [x] **Step 4: Commit** `fix(graph): one jurisdiction name for China`

### Task 6: Extraction evaluation against CUAD (spec 8.3, measurement 1)

**Files:**
- Create: `src/contract_graphrag/evaluation/__init__.py`, `src/contract_graphrag/evaluation/cuad_truth.py`, `src/contract_graphrag/evaluation/extraction_eval.py` (CLI)
- Test: `tests/unit/test_cuad_truth.py`, `tests/unit/test_extraction_eval.py`

**Interfaces:**
- Consumes: `master_clauses.csv`, the graphs normalized by `normalize_graphs` (Task 1; changed at Task 6: `load.prepare` needs OpenArch only to swap `doc_id`, which the scores do not use), `party_key`, `jurisdiction_name` (Task 1), `data/interim/reports/*.json` (Task 5)
- Produces:
  - `truth_for(row: dict[str, str]) -> dict[str, set[str]]`: per field `parties`, `agreement_date`, `effective_date`, `expiration_date`, `governing_law`, `clauses`; parties split on `;` with the `("alias")` part dropped and keyed by `party_key`; dates parsed to ISO (`9/23/98` → `1998-09-23`); clauses = categories whose `-Answer` is `Yes`
  - `facts_for(graph: ContractGraph) -> dict[str, set[str]]`: same fields from the graph
  - `score(pairs: list[tuple[dict, dict]]) -> dict[str, dict[str, float]]`: per field `precision`, `recall`, `tp`, `fp`, `fn` (micro-averaged over contracts)
  - `duplicate_candidates(names: list[str]) -> list[tuple[str, str]]` (D4)
  - `main()`: writes `data/interim/evaluation.json` and `docs/evaluation/phase-3-extraction.md` (per-field table, duplicate rate with the candidate pairs, quote-check discard share, per-contract misses)

- [x] **Step 1: Write the failing tests:** `test_truth_for_vitamin_row` (parties `{"excite", "vitamin shoppe industries"}`, dates `1998-09-23`, law `California`, clauses = the 4 of spec 4.6); `test_empty_answer_is_no_fact`; `test_score_counts` (hand-made pairs → known precision/recall); `test_duplicate_candidates` (`"Excite"`/`"Excite Holdings"` flagged, `"Excite"`/`"Netgrocer"` not).
- [x] **Step 2: Run them** → FAIL.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run them** → PASS; then `uv run python -m contract_graphrag.evaluation.extraction_eval`.
- [x] **Review:** read the report together; for the weakest field, open two misses and say why (extraction error, CUAD annotation, or normalization). Done, baseline: parties 97% / 90%, agreement date 90% / 79%, effective date 100% / 91%, expiration date 100% / 25%, governing law 100% / 100%, clauses 64% / 87% (precision / recall); duplicate rate 6% (one pair, VerticalNet Enterprises LLC / VerticalNet, Inc., likely two companies of one group); 564 of 1284 facts dropped, 418 of them BINDS/BENEFITS edges whose quote does not name the party. Reading the party misses showed the CUAD reader was wrong first (a "(USA)" inside a name, a ";" inside a defined term, curly quotes, a defined term with no parenthesis): fixed with tests, parties went from 90% / 82% to 97% / 90%. Expiration recall is low by design (spec 4.5 #11): CUAD computes dates such as "second anniversary of the Effective Date"; the graph keeps `term_text`.
- [x] **Step 5: Commit** `feat(evaluation): extraction precision and recall against CUAD` and the report `docs: phase 3 extraction evaluation`

### Task 6b: Clause check, a second LLM pass (added after Task 6)

Decided with the user after the baseline: clause precision (64%) is the weakest score that the agent depends on, since cross-document questions count clauses ("how many contracts have a non-compete?"). The first idea, sending CUAD's category definitions in the prompt, was dropped: pass 2 already sends them (phase 2). An audit decided the next step instead.

**Audit (done first, no code):** 30 extras (extracted, not in CUAD) from the six categories with the most, plus 7 controls (in both), judged blind by three Claude subagents that saw only the category, its CUAD question, the quote and its chunk. The judges accepted all 7 controls and rejected 19 of the 30 extras as wrong labels (all 5 Termination For Convenience, all 5 Third Party Beneficiary); 9 were real clauses CUAD did not mark, 2 unclear. So most extras are extraction errors, and they share a pattern: right topic, wrong category.

**Files:** Create `src/contract_graphrag/extraction/clause_check.py`, `src/contract_graphrag/evaluation/clause_audit.py`, `docs/evaluation/clause-audit.json`, `docs/evaluation/clause-check.md`; Modify `extraction/prompt.py` (`CHECK_INSTRUCTIONS`, `check_input`, more near misses), `extraction/llm.py` (`check_clause`), `extraction/facts.py` (`ClauseVerdict`), `graph/load.py` and `evaluation/extraction_eval.py` (read `data/interim/facts_checked/`; report clauses before and after the check); Test `tests/unit/test_clause_check.py`, `tests/unit/test_clause_audit.py`

**Interfaces:**
- Produces: `check_clause(clause, passage, *, client, model) -> ClauseVerdict` (reason, then fits); `check_contract(graph, chunks, *, client, model, saved=None) -> (ContractGraph, list[dict])`; `drop_clauses(graph, clause_ids) -> ContractGraph`; `check_file(name, ...)`; `CHECKED_DIR`, `CHECKS_DIR`, `CHECK_PROMPT_ID`; `audit_items`, `blind`, `tally`; `cuad_rows()`
- CLI: `uv run python -m contract_graphrag.extraction.clause_check [--only]`; `uv run python -m contract_graphrag.evaluation.clause_audit sample | score VERDICTS`

- [x] **Step 1: Write the failing tests:** the check sends the category, its CUAD question, the quote and the passage; a rejected clause is dropped with its edges; saved verdicts are reused only for the same quote and the same check prompt; a new extraction is always the input of the next check (`test_check_file_reads_the_latest_extraction`); audit items are extras and controls, the same for the same seed, and the blind copy has no label.
- [x] **Step 2: Run them** → FAIL.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run them** → PASS (154); then, with the user's yes, `clause_check` on one contract (11 calls), then all 30.
- [x] **Review:** three versions compared on clauses (precision / recall / F1): as extracted 64% / 87% / 0.74; first check prompt 79% / 66% / 0.72; current prompt 78% / 75% / 0.76. The first prompt read the CUAD questions literally ("when in doubt, answer false") and dropped all 8 Uncapped Liability clauses; the current one states CUAD's reading of the liability and assignment categories. Kept with the user: the current prompt (75 of 250 clauses dropped). Known errors and the caveat (rules tuned on the same 30 contracts) are in `docs/evaluation/clause-check.md`. A bug found before the commit: the first version copied the extraction's output aside once and kept reading that copy, so a new extraction would not have been checked; fixed with separate folders and a test.
- [x] **Step 5: Commit** `feat(extraction): check each extracted clause with a second LLM pass` and `docs(evaluation): clause audit and the effect of the clause check`; README "Reproducing the numbers" and Neo4j reloaded with the checked graphs in the next commit.

### Later improvements (noted at Task 6, not in this phase)

- **C. Expiration dates from relative terms.** Compute `expiration_date` in code when `term_text` says "N years/months from the Effective Date" or "the Nth anniversary". Free, deterministic; raises expiration recall (25%).
- **D. Contracts with one party.** Bravatek, Cardlytics and the Federated base agreement keep one party of two; read their preambles and decide whether the header prompt or the quote check drops the second.

### Task 7: README and "done when"

**Files:**
- Modify: `README.md` (phase 3 row → Done; "How phase 3 works" with one pipeline figure; the evaluation table; Neo4j screenshot), `docs/spec.md` only if a decision above changes it (D3, D5)
- Create: `docs/load-pipeline.json` + `docs/load-pipeline.svg` (skill `dev-com-lucca:diagramas`)

- [x] **Step 1:** ASCII proposal of the figure in chat; after the OK, JSON → SVG, render and check. Done: the figure starts at the clause check; three errors were found when comparing it with the code (an example from the first check prompt, two wrong `uses:` lists) and fixed before the commit. The pipeline figure format gained a `database` type (plugin 1.0.1).
- [x] **Step 2:** README and spec updates. Done: README "How phase 3 works", the evaluation table, the Neo4j screenshot with its query, steps 7 to 9 and "Reproducing the numbers"; spec 2 and 9 mention the clause check.
- [x] **Step 3:** full `uv run pytest` and `uv run pytest -m integration` (with services up) → PASS; paste the output. Done: unit tests pass; integration 10 of 11 passed on the first run. `test_extract_vitamin` failed once and passed on the next two runs (the last one logged: every ground-truth fact found, 14 clauses extracted). Cause not known: the run-to-run variation of the LLM, or the near-miss rules added to the extraction prompt in Task 6b, which make it more cautious. The graphs in Neo4j were extracted before that prompt change. Later: run the test several times to measure how often it fails.
- [x] **Step 4:** reviewer subagent `dev-com-lucca:revisor` on `phase/3-facts-to-graph` vs `main`, with only the phase goal; findings to the user; agreed ones fixed with a test and recorded below.
- [ ] **Step 5:** with the user's yes: push and open the PR (English, for a reviewer); the user merges.

## Review findings

Fresh-eyes review of the whole branch (Task 7, step 4). It recomputed the evaluation report (identical to the committed one), checked the Neo4j counts against the README, and found 7 issues, 0 critical. All were fixed with a test, as the user agreed.

| # | Severity | Finding | Fix |
|---|---|---|---|
| 1 | important | `load --only` normalized names over the chosen contracts only, so a company spelled differently there became a second `Party` node | names are always normalized over every checked graph; `--only` only picks which contracts are written (`load_plan`) |
| 2 | important | `load --only` on an amendment cleared its `AMENDS` edge and did not write it again when the base was not chosen | `AMENDS` edges are found among every contract and written whenever their amendment is written |
| 3 | minor | after a failed re-extraction, the old checked graph stayed and the load read it as current | the load and the evaluation refuse a checked graph older than its extraction or without one (`stale_checks`) |
| 4 | minor | a party name with no Latin letter or digit got the empty key, so two such companies would merge | the name itself is the key then |
| 5 | minor | `jurisdiction_name` turned "UK" into "Uk" and kept "the" in "the laws of the UK" | short acronyms are kept; a leading "the" is dropped |
| 6 | minor (plausible) | a failed call during the clause check lost the verdicts already paid for; a verdict was reused after a model change | verdicts are saved when a call fails; the model is part of the cache key (existing verdicts were marked `gpt-5.4-mini`, the model that gave them) |
| 7 | minor | Task 5 boxes left unticked | ticked, with what happened |

Checked on the real data after the fixes: normalizing the 30 graphs gives the same output as before; `load --only _AMENDMENT` keeps 31 parties and 2 `AMENDS` edges; `clause_check` makes 0 calls and gives the same checked graphs.
