# Phase 2: Chunks to Facts — Implementation Plan

> Tasks are done one at a time, in order. Each ends with a **Review** step that is checked before the next task starts. Steps use checkboxes (`- [ ]`) to track progress. Claude writes all code and tests; each piece is explained before moving on.

**Goal:** Turn the chunks of one contract into graph facts (nodes and relationships of spec section 4) with an LLM, keep only facts whose quote appears verbatim in their chunk, and check the result for Vitamin Shoppe against a hand-written ground truth.

**Architecture:** Two LLM passes per contract, both with structured output validated by Pydantic. Pass 1 reads the first chunk (the preamble) and returns the contract header: title, type, dates and the parties with their in-contract aliases. Pass 2 reads every chunk, with the party list from pass 1 in the prompt, and returns clauses, jurisdiction and term facts, each with a verbatim quote. Code then drops facts whose quote is not in the chunk, and merges what is left into one `ContractGraph` (spec 4), which validates node labels, relationship types and allowed triples. Nothing is written to Neo4j in this phase.

**Tech Stack:** Python 3.12, uv, Pydantic v2, OpenAI SDK `responses.parse(text_format=...)`, pytest.

**Spec:** `docs/spec.md` (sections 4, 8.1, 8.3 measurement 1, 9 phase 2)

## Global Constraints

- Done when (spec 9, phase 2): the Vitamin Shoppe extraction matches section 4.6 (1 contract, 2 parties, 1 jurisdiction, 4 clauses, 23 relationships, as corrected by D2) and the tests pass.
- Node labels: `Contract`, `Party`, `Clause`, `Jurisdiction`. Relationship types: `PARTY_TO {role}`, `HAS_CLAUSE`, `BINDS`, `BENEFITS`, `GOVERNED_BY`, `AMENDS`. Allowed triples exactly as spec 4.4. Anything else is rejected by Pydantic before it leaves the extraction module.
- Every relationship and every `Clause` carries `chunk_id` (the uuid5 chunk id from phase 1).
- `Clause.category` is one of the 33 CUAD clause categories: the `master_clauses.csv` columns from `Most Favored Nation` to `Third Party Beneficiary`. The other 8 columns (Document Name, Parties, dates, Renewal Term, Notice Period, Governing Law) feed `Contract`, `Party` and `Jurisdiction`.
- One `Clause` node per (contract, category) (spec 4.6 counts 4 clauses for 4 categories). `clause_id = uuid5(contract_key + "/" + category)`. `text` holds the first verified quote; `BINDS`/`BENEFITS` are the union over all verified quotes of that category.
- Facts only from what CUAD annotates (spec 4.5 #12). Redacted text (`[***]`) is never filled in.
- `expiration_date` only when the text gives a calendar date; otherwise null, and `term_text` always holds the term clause (spec 4.5 #11).
- `AMENDS` is part of the schema models but is not extracted in this phase (it needs a second contract; phase 3, Federated).
- `Contract.doc_id` in this phase is the `contract_key` (PDF stem); phase 3 swaps it for the OpenArch document id at load time.
- Input is `data/interim/chunks/<contract>.json` from phase 1 (`id`, `index`, `section`, `text`); output is `data/interim/facts/<contract>.json`. Both under `data/`, gitignored.
- Configuration from `.env`: `OPENAI_API_KEY` (already there), new `LLM_MODEL` (decision D1). No key in code or Git.
- Unit tests use a fake OpenAI client (as in phase 1); the real LLM only runs in tests marked `integration`.
- Repository in English only; personal notes in `notes/` (gitignored).

## Review Focus

1. The LLM changes whitespace or line breaks inside a quote (the chunks keep PDF line breaks). Expected: the quote check compares after collapsing runs of whitespace, and nothing else is normalized, so a reworded quote is still dropped (Task 3).
2. A clause names a party by its alias ("Client") or by a name not in the header. Expected: aliases resolve to the header party; an unknown name drops that edge, not the whole clause, and is counted in the report (Task 5).
3. The LLM returns a category outside the 33, or a relationship outside the allowed triples. Expected: structured output already blocks the first; `ContractGraph` raises `ValidationError` naming the bad triple for the second (Tasks 1, 4).
4. The same category appears in several chunks (Vitamin Shoppe has 3 Anti-Assignment quotes). Expected: one `Clause` node, edges unioned, no duplicate edge (Task 5).
5. The LLM call fails or refuses on one chunk. Expected: the error names the chunk id; the CLI reports it and exits 1 instead of writing a partial graph silently (Tasks 4, 6).

## Decisions taken before Task 1

- **D1. Extraction model.** Decided: OpenAI, through the SDK and key already set up in phase 1; the model name lives in `LLM_MODEL`. Cost for one contract (30 chunks) is cents.
- **D2. The 14 `BINDS`/`BENEFITS` edges of spec 4.6.** CUAD marks 4 categories in Vitamin Shoppe: Anti-Assignment, Cap On Liability, Uncapped Liability (all mutual: 4 edges each = 12) and License Grant. License Grant has two quotes: the User Data license (Client to Excite: 2 edges) and a mutual trademark license (4 edges). 14 counts only the User Data license; the union rule above gives 16, so 23 relationships. Decided: keep the union rule; spec 4.6 corrected to 16 and 23.
- **D3. What "matches 4.6" means when the LLM finds a clause CUAD did not annotate.** Decided: done when nothing expected is missing; every extra fact is listed and judged by hand at the review (a CUAD omission is kept and noted, an LLM error leads to a prompt fix).

---

### Task 1: Graph schema models

**Files:**
- Create: `src/contract_graphrag/extraction/__init__.py`, `src/contract_graphrag/extraction/schema.py`
- Test: `tests/unit/test_schema.py`

**Interfaces:**
- Produces:
  - `CLAUSE_CATEGORIES: tuple[str, ...]` (the 33, CSV spelling) and `ClauseCategory = Literal[...]` built from it
  - `ContractNode(doc_id: str, title: str, contract_type: str | None, agreement_date: date | None, effective_date: date | None, expiration_date: date | None, term_text: str | None, auto_renew: bool | None, notice_period_days: int | None)`
  - `PartyNode(name: str, aliases: list[str])`, `ClauseNode(clause_id: str, category: ClauseCategory, text: str, chunk_id: str)`, `JurisdictionNode(name: str)`
  - `Relationship(type: Literal["PARTY_TO","HAS_CLAUSE","BINDS","BENEFITS","GOVERNED_BY","AMENDS"], source: str, target: str, chunk_id: str, role: str | None = None)`; `source`/`target` are node keys (`doc_id`, `name`, `clause_id`)
  - `ContractGraph(contracts, parties, clauses, jurisdictions: lists of the nodes above, relationships: list[Relationship])` with a model validator that checks every endpoint exists, the (source label, type, target label) is in spec 4.4, `role` is set only and always on `PARTY_TO`, and no relationship is repeated
  - `ContractGraph.counts() -> dict[str, int]` (per node label and per relationship type)
  - All models `extra="forbid"`
- [x] **Step 1: Write the failing tests:** `test_valid_graph_is_accepted` (a small Vitamin-Shoppe-shaped graph, `counts()` as built); `test_unknown_relationship_type_is_rejected` (`"SIGNED"`); `test_triple_outside_schema_is_rejected` (`Party -GOVERNED_BY-> Contract`); `test_unknown_clause_category_is_rejected`; `test_relationship_to_missing_node_is_rejected`; `test_extra_property_is_rejected` (`Party(name=..., aliases=[], ceo="x")`); `test_party_to_requires_role`; `test_there_are_33_categories`.
- [x] **Step 2: Run them** `uv run pytest tests/unit/test_schema.py -v` → FAIL (import error).
- [x] **Step 3: Implement** `schema.py` (`uv add pydantic` so the direct dependency is declared).
- [x] **Step 4: Run them** → PASS.
- [x] **Review:** walk through the model validator against spec 4.4; show one rejected graph's error message. Done: the 33 categories equal the CUAD CSV columns; `Excite -GOVERNED_BY-> Contract` fails with "triple not allowed by the schema: Party -GOVERNED_BY-> Contract". Added tests for role only on `PARTY_TO` and for repeated relationships; a node key used twice is also rejected.
- [x] **Step 5: Commit** `feat(extraction): Pydantic models for the graph schema`

### Task 2: Ground truth for Vitamin Shoppe

**Files:**
- Create: `tests/fixtures/vitamin_shoppe_expected.json`, `src/contract_graphrag/extraction/compare.py`
- Test: `tests/unit/test_compare.py`

**Interfaces:**
- Consumes: `ContractGraph` (Task 1)
- Produces:
  - The fixture: a `ContractGraph` in JSON, written by hand from the CUAD annotations (`CUAD_v1.json`) and the phase 1 chunk ids, following decision D2. Also reused by the phase 4 integration tests.
  - `@dataclass CompareReport(missing: list[str], extra: list[str], counts_actual: dict, counts_expected: dict)`; `missing`/`extra` are readable fact strings such as `"BINDS Anti-Assignment -> Excite, Inc."`
  - `compare_graphs(actual: ContractGraph, expected: ContractGraph) -> CompareReport`. Compares party names, jurisdiction name, clause categories and (type, category or doc, party) edges, ignoring case and surrounding punctuation. Not compared: quote text, `chunk_id`, `role` wording, dates (reported in the review instead).
- [x] **Fixture first (2026-12-04):** `tests/fixtures/vitamin_shoppe_expected.json` written from the CUAD quotes; `clause_id(contract_key, category)` added to `schema.py` (uuid5 of `"key:category"`, same pattern as the chunk ids); `tests/unit/test_ground_truth.py` checks validity, the spec 4.6 counts (8 BINDS + 8 BENEFITS, 23 relationships) and the clause ids. License Grant edges point to chunk 12 (mutual trademark license); the User Data license (chunk 14) adds no new edge.
- [x] **Step 1: Write the failing tests:** `test_fixture_is_a_valid_graph` (loads and validates; counts equal spec 4.6 as fixed by D2); `test_identical_graphs_have_no_differences`; `test_missing_and_extra_edges_are_reported` (drop one `BINDS`, add one `BENEFITS` → one line each).
- [x] **Step 2: Run them** → FAIL.
- [x] **Step 3: Write the fixture and implement** `compare_graphs`. Tests as written (`tests/unit/test_compare.py`): identical graphs, a missing `BINDS`, an extra Exclusivity clause, case and punctuation in names, ids/quotes/roles ignored.
- [x] **Step 4: Run them** → PASS.
- [ ] **Review:** the Lucca reads the fixture next to the CUAD quotes and confirms each of the edges; spec 4.6 is updated if D2 changed the numbers.
- [x] **Step 5: Commit**, made as two commits: `6daecd3 test(extraction): Vitamin Shoppe ground truth graph` and `c374f0f feat(extraction): compare an extracted graph with the ground truth`.

### Task 2b: Fix the semicolon in the phase 1 chunks (added 2026-12-04)

Found by checking every CUAD quote of the 30 contracts against our chunks: only 693/758 (91.4%) appear verbatim, because LiteParse output has U+037E GREEK QUESTION MARK instead of ";" (368 times) and leftover `<u>` tags. Replacing both gives 756/758 (99.7%); of the 2 left, one quote spans two chunks and one is a table heading. Without this fix the quote check (Task 3) would drop true facts. Decided: fix it inside phase 2 (decision B), not on a separate branch.

**Files:**
- Modify: `src/contract_graphrag/ingestion/clean.py`
- Test: `tests/unit/test_clean.py`

- [x] **Step 1: Write the failing tests:** `test_greek_question_mark_becomes_semicolon`; `test_underline_tags_are_removed` (`<u>("Company")</u>` -> `("Company")`); `test_cjk_punctuation_is_kept` (a narrow replace, not full NFKC, which would rewrite the Leju contracts' full-width punctuation).
- [x] **Step 2: Run them** -> FAIL.
- [x] **Step 3: Implement** in `clean_markdown`.
- [x] **Step 4: Run them** -> PASS; re-save the chunks (`preview_chunks.py --all --save`) and re-ingest (`ingest` CLI); chunk ids stay the same (positional), changed texts are re-embedded.
- [x] **Review:** rerun the CUAD quote check: 756/758 expected. Done: 756/758 (99.7%) on the new chunks, the same 2 left. Found while re-saving: removing `<u>` tags shortens the text, so cut points inside long sections moved in 10 contracts and 3 contracts lost one chunk each (Cardlytics 84→83, China Real Estate 28→27, Leju 29→28): 621 → 618 chunks. The semicolon swap alone never moved a cut (same length). Ids stay positional, so earlier ids are kept and only each shortened contract's last id is gone; safe now because no graph references chunk ids yet. Vitamin Shoppe: 3 chunks changed (semicolon only), same 30 ids, ground truth unaffected (it holds no U+037E). Re-ingest: 30 contracts, 618 chunks, 0 failed, every `check_indexed` passed. README updated to 618.
- [x] **Step 5: Commit** `0a6c344 fix(ingestion): restore semicolons and drop underline tags`

### Task 3: Verbatim-quote check

**Files:**
- Create: `src/contract_graphrag/extraction/verify.py`
- Test: `tests/unit/test_verify.py`

**Interfaces:**
- Produces: `quote_in_chunk(quote: str, chunk_text: str) -> bool`. True when the quote, after collapsing every run of whitespace to one space and stripping the ends, is a substring of the chunk text normalized the same way. Case, punctuation and quote marks are not normalized. Empty or whitespace-only quote → False.
- [x] **Step 1: Write the failing tests:** `test_exact_quote_is_found`; `test_line_breaks_and_double_spaces_are_ignored` (with a real Vitamin Shoppe Governing Law quote, whose CUAD text has long space runs); `test_reworded_quote_is_rejected` (one word changed); `test_quote_from_another_chunk_is_rejected`; `test_empty_quote_is_rejected`; `test_case_change_is_rejected`; plus the regression guard `test_ground_truth_quotes_are_in_their_chunks` (skipped when `data/` is missing).
- [x] **Step 2: Run them** → FAIL.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run them** → PASS.
- [x] **Review:** run the check over every CUAD quote of Vitamin Shoppe against its chunks: each annotated quote should be found in some chunk. A miss shows a cleaning or chunking difference from phase 1, recorded here. Done: 16/16 found; a paraphrase of the chunk 20 assignment sentence ("can" for "may") is rejected.
- [x] **Step 5: Commit** `d1c71e0 feat(extraction): verbatim-quote check`

### Task 4: LLM extraction of one chunk

**Files:**
- Create: `src/contract_graphrag/extraction/facts.py` (LLM output models), `src/contract_graphrag/extraction/prompt.py`, `src/contract_graphrag/extraction/llm.py`
- Modify: `src/contract_graphrag/config.py` (add `llm_model: str`), `.env.example` (add `LLM_MODEL=`)
- Test: `tests/unit/test_llm.py`

**Interfaces:**
- Consumes: `ClauseCategory` (Task 1)
- Produces:
  - `facts.py`, what the LLM is allowed to return (strict structured output; every fact has `quote`):
    - `PartyFact(name: str, role: str, aliases: list[str], quote: str)`
    - `ContractHeader(title: str, contract_type: str | None, agreement_date: date | None, effective_date: date | None, parties: list[PartyFact], quote: str)`
    - `ClauseFact(category: ClauseCategory, quote: str, binds: list[str], benefits: list[str])` (party names or aliases)
    - `JurisdictionFact(name: str, quote: str)`
    - `TermFact(term_text: str, expiration_date: date | None, auto_renew: bool | None, notice_period_days: int | None, quote: str)`
    - `ChunkFacts(clauses: list[ClauseFact], jurisdiction: JurisdictionFact | None, term: TermFact | None)`
  - `prompt.py`: `HEADER_INSTRUCTIONS: str`, `CHUNK_INSTRUCTIONS: str`, `chunk_input(chunk_text: str, parties: list[PartyFact]) -> str`. The instructions state: quote verbatim from the chunk, never fill redactions, only the listed categories, a mutual clause binds and benefits both parties, a party not mentioned gets no edge, return empty lists when the chunk has nothing. Names: a jurisdiction by its short name ("California", not "State of California") and a party by its full legal name from the preamble, because `compare_graphs` treats a different name as one missing plus one extra fact on the node and on every edge that points to it (found at the Task 2 review).
  - `llm.py`:
    - `extract_header(chunk: dict, client, settings) -> ContractHeader`
    - `extract_chunk(chunk: dict, parties: list[PartyFact], client, settings) -> ChunkFacts`
    - Both call `client.responses.parse(model=settings.llm_model, instructions=..., input=..., text_format=..., temperature=0)` and return `.output_parsed`. A `None` result (refusal) or an API error raises `ExtractionError(f"chunk {chunk['id']}: ...")`.
- [x] **Step 1: Write the failing tests** with a fake client whose `responses.parse` records its arguments and returns a canned object: `test_header_is_returned_parsed`; `test_chunk_prompt_lists_the_parties_and_aliases`; `test_model_comes_from_settings`; `test_refusal_raises_with_chunk_id`; `test_api_error_raises_with_chunk_id`.
- [x] **Step 2: Run them** → FAIL.
- [x] **Step 3: Implement** the three files and the setting.
- [x] **Step 4: Run them** → PASS.
- [x] **Review:** one real call of `extract_chunk` on the Vitamin Shoppe chunk holding section 15 (assignment) and show the raw `ChunkFacts`. Read the prompt together. Done (2026-12-04): model chosen by a probe call on the Vitamin Shoppe governing-law chunk: `gpt-5.4-mini` and `gpt-4.1-mini` both accept structured output with `temperature=0` and answered the same; `gpt-5.4-mini` kept as the `llm_model` default (also in `.env.example`). Deviation: the functions take `model: str` instead of `settings`, like `embed_texts` in phase 1, so tests need no `.env`. Real run: header on chunk 0 gives the two parties with roles Excite/Client and the 1998-09-23 dates; chunk 20 gives Anti-Assignment binding and benefiting both (named by alias) and jurisdiction "California"; every quote passes `quote_in_chunk`. Tests also check that the instructions list all 33 categories.
- [x] **Step 5: Commit** `c011739 feat(extraction): LLM extraction of one chunk with structured output`

### Task 5: Merge one contract into a graph

**Files:**
- Create: `src/contract_graphrag/extraction/build.py`
- Test: `tests/unit/test_build.py`

**Interfaces:**
- Consumes: `facts.py` models (Task 4), `quote_in_chunk` (Task 3), `ContractGraph` (Task 1)
- Produces:
  - `@dataclass BuildReport(kept: int, discarded_quotes: list[str], unknown_parties: list[str], value_mismatches: list[str])`
  - `build_contract_graph(contract_key: str, chunks: list[dict], header: ContractHeader, facts: dict[str, ChunkFacts]) -> tuple[ContractGraph, BuildReport]` (`facts` keyed by chunk id). Steps: drop every fact whose quote fails `quote_in_chunk` against its own chunk (header against the first chunk); resolve party mentions through names and aliases from the header (case-insensitive); one `Clause` per category with first quote and edges unioned; first verified jurisdiction and term win; build the nodes and relationships with their `chunk_id`.
- **Value check (added 2026-12-04):** a verified quote is not enough, since the LLM can cite a real sentence and conclude something else ("governed by ... the State of Texas" as proof of `GOVERNED_BY California`). So the extracted value must also appear inside its own quote, compared like `quote_in_chunk` (whitespace only): the jurisdiction name in the governing-law quote; for each `BINDS`/`BENEFITS` edge, the party's name or one of its aliases in the clause quote, or a mutual phrase ("each party", "either party", "neither party", case-insensitive) that names both parties. A failing edge is dropped and listed in `BuildReport.value_mismatches`.
- [x] **Step 1: Write the failing tests** with hand-made facts (no LLM): `test_jurisdiction_not_in_its_quote_is_discarded` (Texas quote, California value); `test_party_named_only_by_mutual_phrase_is_kept`; `test_fact_with_unverified_quote_is_discarded`; `test_alias_resolves_to_party`; `test_unknown_party_drops_only_that_edge`; `test_same_category_in_two_chunks_gives_one_clause_with_union_of_edges`; `test_every_relationship_has_the_chunk_id_of_its_fact`; `test_clause_id_is_stable_across_runs`.
- [x] **Step 2: Run them** → FAIL.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run them** → PASS.
- [x] **Review:** trace the union rule on the Vitamin Shoppe License Grant case by hand (D2). Done (2026-12-05): the facts a perfect LLM would return (ground-truth clauses named by alias, the California sentence, plus the one-way User Data license of chunk 14) built on the real chunks give `compare_graphs` missing [] and extra [], the same counts as the fixture, and a clean report (8 facts kept). License Grant keeps the chunk 12 quote; chunk 14 adds no edge. Deviation: the value check ignores case (clauses in capitals, "EITHER PARTY"), while the quote check still does not; added tests for a party not named in its clause quote and for the first verified jurisdiction winning; mutual phrases also include "both parties" and "the parties".
- [x] **Step 5: Commit** `feat(extraction): merge chunk facts into a contract graph`

### Task 6: Extract Vitamin Shoppe (phase "done when")

**Files:**
- Create: `src/contract_graphrag/extraction/extract.py` (CLI)
- Test: `tests/integration/test_extract.py`

**Interfaces:**
- Consumes: everything above
- Produces:
  - `extract_contract(chunks_path: Path, client, settings) -> tuple[ContractGraph, BuildReport]`: header from the first chunk, `extract_chunk` on every chunk, `build_contract_graph`.
  - CLI: `uv run python -m contract_graphrag.extraction.extract --only SUBSTRING` writes `data/interim/facts/<contract>.json` and prints `counts()`, the `BuildReport` and the token use. Exit 1 on any `ExtractionError`, with no output file written.
- [x] **Step 1: Write the failing test** `test_vitamin_shoppe_matches_ground_truth` (marked `integration`, real LLM): `compare_graphs(actual, fixture).missing == []`, node counts equal the fixture, `extra` printed for the review.
- [x] **Step 2: Run it** `uv run pytest -m integration tests/integration/test_extract.py -v` → FAIL (import error).
- [x] **Step 3: Implement.**
- [x] **Step 4: Run it** → PASS (twice, to see whether the LLM is stable at `temperature=0`).
- **Deviations (2026-12-07):** `extract_contract(chunks_path, client, *, model)` takes the model name, not the settings, like `llm.py`. The integration test is `tests/integration/test_extract_vitamin.py`, since pytest cannot collect two test modules with the same name. Added offline tests (`tests/unit/test_extract.py`, fake LLM): the header call comes first, then one call per chunk; the answers reach the graph; `MeteredClient` adds up the tokens. `MeteredClient` wraps the OpenAI client to count tokens without changing `llm.py`. The integration test compares node counts only for Contract, Party and Jurisdiction: an extra clause is judged by hand (D3), not failed.
- **Known before the run (found at the Task 4 review, 2026-12-05):** on Vitamin Shoppe chunk 1 the model returned 6 clauses where CUAD annotates none: Price Restrictions, Revenue/Profit Sharing and License Grant on sentences that are not about prices, revenue or licenses, and Exclusivity and Revenue/Profit Sharing twice despite "one entry per category". Every quote was verbatim, so the quote check keeps them: the error is classification, not citation. These will show up as `extra`; first prompt changes to try: a one-line definition per category, "return nothing when unsure", and counter-examples. Also seen: at `temperature=0` the quote for the same clause came out longer on a second run, so runs are not fully repeatable.
- [x] **Review:** run the CLI with `--only VITAMIN`; show counts, the compare report and the discarded quotes; judge each extra fact (D3). Record the share of discarded facts (spec 8.3 extraction health) and the cost.
  - Done (2026-12-07), four real runs, `missing == []` in all of them. First prompt: 15 and 13 clauses, the extras mostly wrong (Minimum Commitment on an estimate "not guaranteed", Ip Ownership Assignment on "Client will retain", Warranty Duration on a disclaimer, Termination For Convenience on a termination after a named event); 14 of 48 facts dropped (29%), nearly all value mismatches.
  - Prompt change (`prompt.py`): each category is sent with CUAD's own definition (README "Category List", CC BY 4.0), the model is told to leave out a clause it is not sure of, and the near misses above are listed as general rules. Test `test_every_category_is_sent_with_its_cuad_definition`.
  - Second prompt: 12 and 11 clauses. Extras of the last run judged against CUAD's definitions: Revenue/Profit Sharing, Ip Ownership Assignment, No-Solicit Of Customers and Post-Termination Services fit them although CUAD's answer is "No" (the ground truth is incomplete); Exclusivity and Audit Rights are arguable; Non-Transferable License is wrong. Price Restrictions and Non-Disparagement came back in one run but not the next, so the rest looks like run-to-run variation; 8 of 33 facts dropped (24%). Tuning stops here: tuning further on one contract would fit the prompt to it; the other 29 contracts will show whether it generalizes.
  - Cost per run (31 calls, gpt-5.4-mini at US$ 0.75 / 4.50 per million input / output tokens): about 47k + 3.8k tokens, US$ 0.05, with the first prompt; about 82k + 3k tokens, US$ 0.075, with the definitions. The four runs cost about US$ 0.25.
- [x] **Step 5: Commit** `feat(extraction): extract one contract end to end`

### Before the PR

- [x] Reviewer subagent reads the branch diff without our conclusions; findings brought to the Lucca, agreed ones fixed with a test first and recorded here.
  - Done (2026-12-07): 12 findings, each reproduced by the reviewer with a script. All fixed with a test first except 11 (stated in the PR):
    - Crashes (1, 6, 10), commit `fix(extraction): one bad answer fails only its contract`. An answer that does not fit its shape raised pydantic's `ValidationError` past `ExtractionError`; a party listed twice or without a role crashed `ContractGraph`; a failed contract left its old output looking current. Now each is an `ExtractionError` for that contract only, the duplicate or role-less party is reported, and `extract_to_file` removes the old output on failure.
    - Weak value check (2, 3, 4, 7), commit `fix(extraction): tighten the value check`. Substring match ("Kansas" in "Arkansas") is now whole-word; "the parties" no longer counts as mutual ("the parties' customers" names no one; a true "The parties agree" clause now reports the unnamed party instead of hiding it); clause, jurisdiction and term quotes need 4 words; an alias two parties share resolves to neither. Not fixed: "Virginia" inside "West Virginia" is a whole word, so it still passes (rare). New safety-net test `test_perfect_facts_rebuild_the_ground_truth` rebuilds the Vitamin Shoppe ground truth from perfect facts on the real chunks with nothing dropped.
    - Unproven facts (5, 8, 9, 12), commit `fix(extraction): check the header, the governing law and the term values`. The header's quote must be in the first chunk and name the title (reported, the title kept); a jurisdiction quote must speak of law (no more "a Delaware corporation"), and a later different jurisdiction is reported instead of dropped in silence; a term value its quote does not show (renewal, notice days, year of expiration) is set to None and reported; the Greek question mark in `clean.py` is written as an escape.
    - Finding 11: the integration test checks D3 (`missing == []`), not the 4 clauses and 23 relationships of spec 4.6; the PR says so.
- [x] README: a short "Phase 2" section (how to run the extraction, the Vitamin Shoppe result); phases diagram updated.
- [x] Push and open the PR `phase/2-chunks-to-facts` → `main` only after the Lucca says yes: PR #2, merged by the Lucca on 2026-12-07 (merge commit `e555eec`).
