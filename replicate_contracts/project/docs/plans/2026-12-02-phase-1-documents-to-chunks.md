# Phase 1: Documents to Chunks — Implementation Plan

> Tasks are done one at a time, in order. Each ends with a **Review** step that is checked before the next task starts. Steps use checkboxes (`- [ ]`) to track progress.

**Goal:** A script that takes CUAD contract PDFs, cuts them into chunks, embeds the chunks and stores them in OpenArch, plus a `search_chunks` function that finds them again, optionally filtered by contract.

**Architecture:** Pure functions for each stage (select → parse → chunk → embed → Parquet), a thin HTTP client for the OpenArch REST API, and an `ingest` CLI that chains them per contract. OpenArch does not chunk or embed: it stores the Parquet we upload as a `SysEmbeddings` child of the contract and indexes it in OpenSearch.

**Tech Stack:** Python 3.12, uv, LiteParse, OpenAI (`text-embedding-3-small`), pyarrow, httpx, pydantic-settings, pytest.

**Spec:** `docs/spec.md` (sections 2, 6.5, 9 phase 1, 9.2)

## Global Constraints

- Done when (spec 9, phase 1): the Vitamin Shoppe contract is chunked in OpenArch and `search_chunks` returns its chunks, also filtered by `doc_id`.
- Embedding model `text-embedding-3-small` called with `dimensions=1024` (the OpenArch index is fixed at 1024). The same model embeds chunks and questions.
- Configuration only from environment / `.env`: `OPENARCH_URL`, `OPENARCH_USER`, `OPENARCH_PASSWORD`, `OPENAI_API_KEY`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS`. No key or password in code or in Git.
- Personal notes stay in `notes/` (gitignored); data in `data/` (gitignored). Nothing under those two is committed.
- Package lives in `src/contract_graphrag/`; dependencies added with `uv add` (dev tools with `uv add --dev`); commands run with `uv run`.
- OpenArch rules (read in its source code):
  - The contract (`SysFile`) must carry the mixin `SysHasEmbeddings` before it can get an embeddings child.
  - The embeddings child is a `SysEmbeddings` named `_e_openai1024`; its file goes in `sysemb_embeddings`. The part after `_e_` (`openai1024`) is the embedding type.
  - Parquet columns: `id` (string), `type` (string), `vector` (list of double), `text` (string), `location` (struct). Upload MIME type: `application/x-parquet`.
  - A Parquet that OpenArch cannot read is indexed as ZERO rows, with no error returned. Only a count check catches it.
  - Chunk ids that are valid UUIDs are kept as-is; other ids are rewritten. So chunk ids are UUIDs (uuid5), to keep them stable for the graph phase.
  - Indexed chunks are keyed by id across ALL documents (found at the Task 6 review): a second document with the same chunk ids takes them over, silently, and deleting it removes them from the index. Chunk ids must therefore be unique across contracts: `contract_key` is the PDF file name, unique in the subset; tests use a random key per run.
  - Uploaded files (PDF, Parquet) are stored inside the `openarch-app` container (`/deployments/nxserver/data/nxserver/data/binaries`, named by the SHA-256 of their content), first with no volume (they survived a restart but not a re-created container, while MongoDB and OpenSearch kept pointing to them). Fixed at the Task 6 review: volume `openarch-data` on `/deployments/nxserver/data` (mounted at that level because the folder exists in the image owned by the OpenArch user; a volume on the deeper `binaries` folder was owned by root and uploads failed with 500). Checked: a PDF survives `up --force-recreate`.
  - Lookups by path (`GET /api/documents/path/...`) see a new document at once; HXQL queries (`POST /api/query`) only after indexing. `find_child` uses the path.
  - Document names are cut at 100 characters (found at the Task 8 review, not in the source): one subset file name has 105, so the lookup by full name missed and every rerun created a new document (with a numeric suffix), which took the chunks over. Fixed with `document_name()` in `openarch.py`: a long name keeps its beginning and extension plus 8 characters of its hash, the same on every run.
  - HXQL queries (`POST /api/query`) return 10 documents unless the body has `"limit"`; `totalCount` gives the full number.
- Vector search endpoint: `POST /api/query/embeddings` with `{"vector": [...], "embeddingType": "openai1024", "query": "<HXQL>", "limit": k}`; results in `embeddings[]` with `sysembed_id`, `sysembed_docId`, `sysembed_text`, `sysembed_score`.
- All OpenArch requests: Basic auth and header `HXCS-REPOSITORY: default`. Root folder id `00000000-0000-0000-0000-000000000000`.

## Review Focus

1. A Parquet OpenArch cannot parse → zero chunks indexed, silently. Expected: ingestion checks the indexed count equals the chunk count and fails loudly otherwise (Task 7).
2. Running ingestion twice → duplicated contracts or chunks. Expected: the second run updates in place; one contract document, same chunk count (Task 8).
3. A section longer than the cap, or an empty section → oversized or empty chunks. Expected: every chunk has 1 to `max_chars` characters (Task 3).
4. The `doc_id` filter leaks other contracts. Expected: with two contracts loaded, a filtered search returns only the requested one (Task 8).
5. Wrong vector size (1536 instead of 1024). Expected: `embed_texts` raises `ValueError` before anything is uploaded (Task 4).

---

### Task 1: Select the subset of contracts

**Files:**
- Create: `src/contract_graphrag/ingestion/__init__.py`, `src/contract_graphrag/ingestion/subset.py`
- Test: `tests/unit/test_subset.py`
- Modify: `pyproject.toml` (pytest config: `testpaths = ["tests"]`, marker `integration`)

**Interfaces:**
- Produces: `select_subset(cuad_dir: Path) -> list[Path]` (sorted PDF paths); `SUBSET_PARTIES: tuple[str, ...]`

- [x] **Step 1: Setup.** `uv add --dev pytest`. Add the pytest config and the `integration` marker to `pyproject.toml`.
- [x] **Step 2: Write the failing test** (skips if `data/raw/CUAD_v1` is missing)

```python
def test_subset_has_the_seven_groups():
    pdfs = select_subset(CUAD_DIR)
    names = [p.name.upper() for p in pdfs]
    assert len(pdfs) == 30
    assert all(p.exists() and p.suffix.lower() == ".pdf" for p in pdfs)
    assert any("VITAMINSHOPPE" in n for n in names)
    assert sum("CARDLYTICS" in n for n in names) == 4
```

- [x] **Step 3: Run it.** `uv run pytest tests/unit/test_subset.py -v` → FAIL (import error).
- [x] **Step 4: Implement `select_subset`.** Read `master_clauses.csv`; keep rows whose `Parties` or `Filename` match (case-insensitive) any of `SUBSET_PARTIES = ("bellring", "premier nutrition", "cardlytics", "verticalnet", "federated", "excite", "bravatek", "leju", "yisheng")`. Map each `Filename` to a file under `full_contract_pdf/` by lower-cased stem (the CSV and the folder differ in case and extension).
- [x] **Step 5: Run it.** → PASS.
- [x] **Review:** print the 30 file names grouped by company. Decided: keep all 30 (the CSV gives 4 Leju/Yisheng contracts; the earlier manual count found 3).
- [x] **Step 6: Commit** `feat(ingestion): select the CUAD subset`

### Task 2: PDF to Markdown

**Files:**
- Create: `src/contract_graphrag/ingestion/parse.py`, `src/contract_graphrag/ingestion/clean.py`
- Test: `tests/unit/test_parse.py`, `tests/unit/test_clean.py`

**Interfaces:**
- Produces: `parse_pdf(pdf_path: Path) -> str` (Markdown); `clean_markdown(text: str) -> str`

- [x] **Step 1: Write the failing test** on the Vitamin Shoppe PDF (skip if data missing): result is longer than 5,000 characters and contains `"Excite"` and `"Vitamin Shoppe"`.
- [x] **Step 2: Run it** → FAIL.
- [x] **Step 3: Implement** with `LiteParse(output_format="markdown", ocr_enabled=False, quiet=True)` (LiteParse runs OCR by default); return `result.text`. Raise `ValueError` naming the file when the text is empty (scanned PDF). An empty page comes back as an empty code fence, so fence lines are ignored in that check.
- [x] **Step 4: Run it** → PASS.
- [x] **Review:** write the Markdown to `data/interim/vitaminshoppe.md` and show the first 60 lines. Decided: sections come out as numbered lines with an upper-case title (`1. SPONSORSHIP ON ...`); some contracts (Leju) also have `#` headings. The text carries layout noise: code fences around real text, page numbers, the SEC banner, dash separators, escaped `\*`.
- [x] **Step 5: Commit** `feat(ingestion): parse PDFs to Markdown with LiteParse`
- [x] **Step 6 (added after the review): Clean layout noise.** `clean_markdown` drops code-fence lines (keeping their content), page numbers from 1 up, SEC banner lines and dash-only lines; restores `\*` to `*`; collapses runs of blank lines. Contract sentences are never rewritten. Page-number rule checked on all 30 contracts (253 lone numbers, all page numbers except the `0` cells of a Vitamin Shoppe table). Other banners ("Confidential Treatment ...", `<u>` tags) are left for later.
- [x] **Step 7: Commit** `feat(ingestion): clean layout noise from parsed Markdown`

### Task 3: Markdown to chunks

**Files:**
- Create: `src/contract_graphrag/ingestion/chunking.py`
- Test: `tests/unit/test_chunking.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Chunk: id: str; index: int; section: str | None; text: str`
  - `split_into_chunks(markdown: str, contract_key: str, max_chars: int = 3000, overlap: int = 300) -> list[Chunk]`
  - `chunk_id(contract_key: str, index: int) -> str` = `str(uuid5(CHUNK_NAMESPACE, f"{contract_key}:{index}"))`, with `CHUNK_NAMESPACE = uuid5(NAMESPACE_URL, "contract-graphrag/chunks")`

- [x] **Step 1: Write the failing tests** on small inline Markdown strings shaped like the real CUAD output (5 tests):
  - `test_splits_on_numbered_sections`: preamble chunk with `section=None`, then one chunk per section; the title is glued to the first clause ("1. SPONSORSHIP ON THE WEBCRAWLER HEALTH CHANNEL a) Client will ...").
  - `test_subclauses_stay_inside_their_section`: "1.1", "1.17." and "a)" do not start sections.
  - `test_markdown_headings_also_start_sections`: "#" headings (Leju) start sections.
  - `test_long_section_is_capped_with_overlap`: one 7,000-char section → ≥3 chunks, all `len(text) <= 3000`, and the last 300 chars of chunk n appear at the start of chunk n+1.
  - `test_ids_are_stable_and_no_chunk_is_empty`: same input twice → same ids; ids parse with `uuid.UUID`; indexes are 0..n-1; no blank chunk; another `contract_key` gives other ids.
- [x] **Step 2: Run them** → FAIL.
- [x] **Step 3: Implement.** A section starts at a "#" heading or at a numbered line with an upper-case title (`N. TITLE`, the title ending at the first word with a lower-case letter). Sections longer than `max_chars` are cut with a sliding window of `overlap`, preferring to cut at a paragraph break.
- [x] **Step 4: Run them** → PASS.
- [x] **Review:** `scripts/preview_chunks.py CONTRACT [--show N]` runs parse → clean → chunking on one contract and prints the chunk table. Vitamin Shoppe: 30 chunks, min 100 / avg 1,872 / max 2,980 characters.
- [x] **Step 5 (added after the review): Attachments start sections.** A line with EXHIBIT / SCHEDULE / ANNEX / APPENDIX / ATTACHMENT plus an identifier ("EXHIBIT B", "Schedule C-1") starts a section titled e.g. `EXHIBIT B`. SEC filing labels ("Exhibit 10.26", "Exhibit 28 (h) ...") and mentions inside a sentence ("Exhibit A as amended ...") are excluded. Checked on all 30 contracts: 621 chunks, none over 3,000 characters, none empty, no duplicate ids. In Vitamin Shoppe, "16. GENERAL" went from 8 chunks to 2.
  Known limitations, found by Claude Code while reviewing the chunk output on all 30 contracts, accepted for now:
  - Vitamin Shoppe sections 4 and 12 are not detected (unusual title shapes) and stay inside the previous section.
  - The title of Vitamin Shoppe section 14 is cut mid-sentence ("14. LIMITATION OF LIABILITY EXCEPT UNDER SECTIONS").
  - "EXHIBIT C" appears twice in a row in the Vitamin Shoppe PDF, which gives a 100-character chunk.
  - One Cardlytics file gets the title "SCHEDULE TO" from its own header line.
  - The overlap window starts exactly 300 characters back, which can fall mid-word: Vitamin Shoppe chunk 2 starts with "ments during the term ...". The full word is in the previous chunk, so no text is lost. To fix later: start the overlap at the next space.
- [x] **Step 6: Save the chunks.** `preview_chunks.py --save` writes each contract's chunks to `data/interim/chunks/<contract>.json` (id, index, section, text), so they can be read and reviewed without re-running the pipeline. `--all --save` on the 30 contracts: 30 files, 621 chunks.
- [x] **Step 7: Commit** `feat(ingestion): section-based chunking with size cap`
- [x] **Step 8 (found with the chunk viewer, Task 5): Titles stop at the first sub-clause number.** "16. MISCELLANEOUS 16.1 GOVERNING LAW." became "16. MISCELLANEOUS"; an all-caps disclaimer no longer turns into a paragraph-long title. 69 titles changed across the 30 contracts, chunk texts unchanged. Remaining: a "#" heading can still be long when LiteParse marks a whole paragraph as a heading (China Real Estate: "RECITALS WHEREAS, SINA Corporation, ...", 139 characters). Commit `fix(ingestion): stop section titles at the first sub-clause number`.

### Task 4: Configuration and embeddings

**Files:**
- Create: `src/contract_graphrag/config.py`, `src/contract_graphrag/ingestion/embeddings.py`
- Test: `tests/unit/test_embeddings.py`

**Interfaces:**
- Produces:
  - `class Settings(BaseSettings)`: `openarch_url: str`, `openarch_user: str`, `openarch_password: SecretStr`, `openai_api_key: SecretStr`, `embedding_model: str = "text-embedding-3-small"`, `embedding_dimensions: int = 1024`; reads `.env`. `get_settings() -> Settings` (cached).
  - `embed_texts(texts: list[str], client: OpenAI, model: str, dimensions: int, batch_size: int = 100) -> list[list[float]]`

- [x] **Step 1: Setup.** `uv add openai pydantic-settings`.
- [x] **Step 2: Write the failing tests** with a fake client object exposing `embeddings.create(...)` (no network, no key):
  - `test_batches_and_keeps_order`: 250 texts → 3 calls; output order equals input order.
  - `test_passes_model_and_dimensions`: every call received `dimensions=1024` and the model name.
  - `test_wrong_size_raises`: fake returns 1536-long vectors → `ValueError`.
- [x] **Step 3: Run them** → FAIL.
- [x] **Step 4: Implement** both files.
- [x] **Step 5: Run them** → PASS.
- [x] **Review:** explain what `dimensions` does and why query and chunks must use the same model. No real API call yet: the chunks are embedded for real in Task 7. `get_settings()` checked on the real `.env` (secrets print as `**********`, `EMBEDDING_DIMENSIONS` read as an int).
- [x] **Step 6 (added after the review): `.env.example`.** Template with every variable name and only public defaults, no secrets, so a fresh clone knows which values to fill in.
- [x] **Step 7: Commit** `feat(ingestion): settings and OpenAI embeddings`

### Task 5: Chunks to Parquet

**Files:**
- Create: `src/contract_graphrag/ingestion/parquet.py`
- Test: `tests/unit/test_parquet.py`

**Interfaces:**
- Consumes: `Chunk` (Task 3)
- Produces: `EMBEDDING_TYPE = "openai1024"`, `EMBEDDINGS_DOC_NAME = "_e_openai1024"`, `write_embeddings_parquet(chunks: list[Chunk], vectors: list[list[float]], path: Path, embedding_type: str = EMBEDDING_TYPE) -> Path`

- [x] **Step 1: Setup.** `uv add pyarrow`.
- [x] **Step 2: Write the failing tests:**
  - `test_round_trip`: 3 chunks + 3 random 1024-d vectors → read back with `pyarrow.parquet.read_table`; columns are exactly `id, type, vector, text, location`; values equal the input; `type` is `"openai1024"` on every row.
  - `test_length_mismatch_raises`: 3 chunks, 2 vectors → `ValueError`.
- [x] **Step 3: Run them** → FAIL.
- [x] **Step 4: Implement** with an explicit pyarrow schema: `vector` as `list<float64>`; `location` as a nullable struct `{text: struct{page: int32, paragraph: int32}}` written as all nulls (present because OpenArch's reader expects the column).
- [x] **Step 5: Run them** → PASS.
- [x] **Review:** open the file with pyarrow and show the schema and the first rows. pyarrow replaces pandas here: it already reads Parquet (pandas would call it underneath), so no extra dependency is needed. Done on Vitamin Shoppe with random vectors (30 rows, 331 KB, schema as expected), then the file was deleted so no fake vectors are left behind.
- [x] **Step 6 (requested at the Task 3 review): Chunk viewer.** A script writes a local HTML page (in `data/interim/`, not versioned) listing the contracts and, for each one, its chunks as cards with section title, size and full text, the overlap with the previous chunk highlighted. It reads the saved chunks, so it does not re-run the pipeline. `scripts/view_chunks.py` writes `data/interim/chunks.html`; screenshots in `docs/images/`, shown in the README section "Reviewing the chunks".
  Found on the page, left for later:
  - Page breaks split paragraphs: "Client may update" / blank line / "this list in writing ..." (Vitamin Shoppe). A chunk cut can fall on such a false paragraph break.
  - HTML tags from LiteParse remain in the text, e.g. `67<sup>th</sup>` (Bellring), like the `<u>` tags noted in Task 2.
- [x] **Step 7: Commit** `feat(ingestion): write embeddings Parquet in the OpenArch schema`

### Task 6: OpenArch client

**Files:**
- Create: `src/contract_graphrag/openarch.py`
- Test: `tests/integration/test_openarch.py` (marked `integration`; needs `docker compose -f infra/docker-compose.yml --env-file .env up -d`)

**Interfaces:**
- Consumes: `Settings` (Task 4), `write_embeddings_parquet`, `EMBEDDINGS_DOC_NAME` (Task 5)
- Produces: `ROOT_ID`; `class OpenArchClient(base_url, user, password, repository="default", timeout=60.0)` with:
  - `find_child(parent_id: str, name: str) -> str | None`
  - `get_or_create(parent_id: str, primary_type: str, name: str, title: str | None = None) -> str`
  - `get(doc_id: str) -> dict`
  - `upload(path: Path, mime_type: str) -> str` (upload id)
  - `set_file(doc_id: str, upload_id: str) -> None` (`sysfile_blob`)
  - `add_mixin(doc_id: str, mixin: str) -> None` (keeps existing mixins; no-op if present)
  - `put_embeddings(parent_id: str, upload_id: str) -> str` (creates the `_e_openai1024` child, or replaces its `sysemb_embeddings` if it exists)
  - `wait_for_indexing(timeout_s: int = 30) -> bool`
  - `vector_search(vector: list[float], limit: int, doc_id: str | None = None, embedding_type: str = "openai1024") -> list[dict]` (filter: HXQL `SELECT * FROM SysContent WHERE sys_id = '<doc_id>'`)
  - `OpenArchClient.from_settings(settings) -> OpenArchClient`

- [x] **Step 1: Setup.** `uv add httpx`.
- [x] **Step 2: Write the failing integration test** (in `tests/integration/test_openarch.py`, with a `test_folder` fixture that deletes its folder after the test, and a second test `test_delete_removes_the_chunks_from_search`) `test_round_trip_with_random_vectors` (no OpenAI key needed): create folder `test-<uuid4>` under root → `SysFile` with a small PDF → `add_mixin(..., "SysHasEmbeddings")` twice (second is a no-op) → Parquet of 3 chunks with random vectors → `put_embeddings` → `wait_for_indexing` → `vector_search(vectors[0], 3, doc_id)` returns 3 hits, the first hit's `sysembed_id` equals `chunks[0].id`, all hits have `sysembed_docId == doc_id`.
- [x] **Step 3: Run it.** `uv run pytest -m integration -v` → FAIL.
- [x] **Step 4: Implement** with `httpx.Client` (Basic auth, `HXCS-REPOSITORY` header). Raise on non-2xx with the response body in the message.
- [x] **Step 5: Run it** → PASS.
- [x] **Review:** map each method to the equivalent Swagger call (steps 1–8 of the manual walkthrough), and show the test folder in OpenSearch Dashboards (`localhost:5601`). Done: the method-to-endpoint table is at the top of `openarch.py`; the API was first explored by hand from its OpenAPI description (`/v3/api-docs`). Dashboards skipped: the index (`nuxeo_embeddings`) was read directly and the tests prove chunks go in and out; real chunks are looked at in Task 7. Findings recorded in the OpenArch rules at the top: chunk ids are global, files needed a volume, path lookups vs HXQL. Added `delete(doc_id)`.
- [x] **Step 6: Commit** `feat: OpenArch REST client`

### Task 7: Ingest one contract and search it (phase "done when")

**Requires:** a real `OPENAI_API_KEY` in `.env` from here on.

**Files:**
- Create: `src/contract_graphrag/ingestion/ingest.py`, `src/contract_graphrag/retrieval/__init__.py`, `src/contract_graphrag/retrieval/search.py`
- Test: `tests/integration/test_ingest.py`

**Interfaces:**
- Consumes: everything above
- Produces:
  - `@dataclass class IngestResult: doc_id: str; n_chunks: int`
  - `ingest_contract(pdf_path: Path, folder_id: str, oa: OpenArchClient, openai_client: OpenAI, settings: Settings) -> IngestResult` (contract name and `contract_key` = PDF stem)
  - `@dataclass class ChunkHit: doc_id: str; chunk_id: str; text: str; score: float`
  - `search_chunks(query: str, k: int = 5, doc_id: str | None = None, *, oa: OpenArchClient, openai_client: OpenAI, settings: Settings) -> list[ChunkHit]`
  - CLI: `uv run python -m contract_graphrag.ingestion.ingest [--only SUBSTRING]` (folder `contracts` under root)

- [x] **Step 1: Write the failing test** `test_vitamin_shoppe_end_to_end`: ingest the Vitamin Shoppe PDF → `n_chunks > 0`; a filtered search for all chunks (`k = n_chunks`) returns exactly `n_chunks` hits (Review Focus 1); `search_chunks("Who sponsors the Vitamin Shoppe area?", k=5, doc_id=...)` returns 5 hits from that `doc_id` and at least one contains "Excite".
- [x] **Step 2: Run it** → FAIL.
- [x] **Step 3: Implement** `ingest_contract` as: parse → chunk → embed → Parquet in `data/interim/` → get-or-create contract → upload PDF + `set_file` → `add_mixin` → upload + `put_embeddings` → `wait_for_indexing` → count check (raise `RuntimeError` naming the contract if the indexed count differs). Implement `search_chunks` by embedding the query with the same settings and calling `vector_search`. Order changed at the review: our side first, OpenArch only at the end, so a failure in parsing or OpenAI never leaves a contract with a PDF but no chunks. The count check is a vector search filtered by `doc_id` with `limit = chunks + 10` (OpenArch has no count call); the filter is what makes it a per-contract count.
- [x] **Step 4: Run it** → PASS.
- [x] **Review:** run the CLI with `--only VITAMIN`, then ask 2 sample questions through `search_chunks` and read the hits. This is the phase-1 "done when". Done: `--only VITAMIN` → 30 chunks in 2.4 s; the index holds exactly 30 (no leftovers after re-ingesting). "How can the agreement be terminated?" → "9. TERM AND TERMINATION" first. "Who sponsors the Vitamin Shoppe area?" → the preamble naming Excite is second, after the Exhibit D list of competitors: vector search finds what is similar, not always what answers; to be measured in the evaluation. Chunks seen in OpenSearch Dashboards (Discover, index pattern `nuxeo_embeddings`).
- [x] **Step 5: Commit** `feat: ingest a contract and search its chunks`

### Task 8: All contracts, idempotent

**Files:**
- Modify: `src/contract_graphrag/ingestion/ingest.py`
- Test: `tests/integration/test_ingest.py`

**Interfaces:**
- Produces: `ingest_all(pdfs: list[Path], oa, openai_client, settings) -> tuple[list[IngestResult], list[tuple[Path, str]]]` (results, and (pdf, error) for the failures, so `main` can print them and set the exit code); the CLI without `--only` ingests the subset and prints one line per contract plus totals.

- [x] **Step 1: Write the failing tests:**
  - `test_rerun_is_idempotent`: ingest Vitamin Shoppe twice → same `doc_id`, one document with that name under the folder, same indexed count.
  - `test_doc_filter_isolates_contracts`: ingest Vitamin Shoppe and one Cardlytics contract; a search filtered by each `doc_id` returns only hits with that `doc_id` (Review Focus 4).
  - `test_unchanged_chunks_are_not_re_embedded` (added at the Task 6 review): with a fake OpenAI client, embed the same texts twice → the second run makes no API call; change one text → only that text is sent.
- [x] **Step 1b (added at the Task 6 review): Embedding cache.** Store vectors in `data/interim/` keyed by a hash of the chunk text plus model and dimensions (so a model change never reuses old vectors). Only new or changed texts go to OpenAI. The key is the text, not the chunk id, because ids are positional: a chunk added early shifts every later id while their texts stay the same. OpenArch still receives the whole Parquet of a contract (it cannot update one chunk), so the saving is on OpenAI calls only.
- [x] **Step 2: Run them** → FAIL where behavior is missing.
- [x] **Step 3: Implement** `ingest_all`; a failure on one contract is reported and the loop continues; exit code 1 if any failed.
- [x] **Step 4: Run them** → PASS.
- [x] **Review:** run the full CLI; show the per-contract table (chunks, seconds) and the total cost estimate (tokens × US$ 0.02 / 1M). Done: 30 contracts, 621 chunks, 0 failed, about 2 s per contract, full-run cost about US$ 0.006 (620 distinct texts in the cache: two chunks share a text). A second run made no OpenAI call (cache file unchanged) and took about 0.9 s per contract, but it found 32 documents: one contract duplicated by the 100-character name cut (see the OpenArch rules) and a leftover from a manual test. Fixed with `document_name()`, `test_rerun_is_idempotent` now also runs on that long-name contract; the `contracts` folder was deleted and rebuilt, and two runs in a row both gave 30 documents, no repeated name, 621 chunks. OpenSearch Dashboards shows 621 hits in `nuxeo_embeddings` (screenshot in the README, `docs/images/opensearch-all-chunks.png`).
- [x] **Step 5: Commit** `feat: ingest the full subset`; open the PR `phase/1-documents-to-chunks` → `main`.
- **Code review of the whole branch** (reviewer subagent, read-only, given the code but not our conclusions). No blocking bug. Fixed, each with a test written first:
  - HXQL injection: `vector_search` put `doc_id` into the query text unchecked; in phase 5 the agent (an LLM) supplies it. Now only a UUID is accepted. `find_child` also encodes `/` in names.
  - The count check could pass on stale data: on a rerun the previous chunks have the same ids and often the same count. `check_indexed` now fails on an indexing timeout and compares each chunk's text. A contract with no chunks is an error.
  - The embedding cache is written through a temporary file, so a stop while writing cannot corrupt it.
  - Attachment headings: identifiers are whole words and not short English words ("SCHEDULE OF PAYMENTS"), and a comma or semicolon after them means a mention. Only "SCHEDULE TO" changed in the 30 contracts; no chunk text changed.
  - Smaller: test probes follow the configured vector size, the delete test cleans up after a failure, `preview_chunks.py` handles a contract with no chunks.
  - Left as known limitations (no effect on the subset): the `httpx.Client` is never closed; `select_subset` would silently keep one of two PDFs whose names differ only in case.
