# `matter_dossier_audit` — Architecture, Routing & Empirical Performance

> **Scope:** Authoritative technical reference for the 3-Phase (+ Phase 0) **Matter Dossier Audit** pipeline in [`dealroom_harness/pipelines/matter_dossier_audit.py`](file:///Users/dc/dealroom/dealroom_harness/pipelines/matter_dossier_audit.py), its zero-leakage router in [`dealroom_harness/pipelines/strategy_router.py`](file:///Users/dc/dealroom/dealroom_harness/pipelines/strategy_router.py), its vLLM/Qwen3 optimizations in [`dealroom_harness/llm.py`](file:///Users/dc/dealroom/dealroom_harness/llm.py), and disk-verified telemetry on `diligence/media-recap` (`2,600` documents, `113.96 MB`, `188.9M` extracted chars / `~47.2M` tokens).
>
> **Zero-Leakage Guarantee:** Neither the pipeline nor this document reads `task.json["criteria"]` or pre-baked summaries. All run metrics are pulled from summary fields of saved `record.json` artifacts, Phase-0 checkpoint JSONs, and `.lm_cache/ledger.jsonl`.

---

## 1. Overview & Design Motivation

### Why Tier-2 VDRs Break Naive Solvers

Across the Harvey Labs `diligence/*` benchmark suite (11 Tier-2 VDRs), rooms span **`2,600–4,061` files** (`113.96–303.61 MB` on disk) across `11–21` top-level folders, mixing dense Word agreements, `.xlsx` workbooks (`4.6%–34.3%` of files), `.eml` threads (`2.5%–16.3%`), `.pptx` board decks, and Board/Committee minutes. On `diligence/media-recap` alone, extracted text totals **`188,916,608` characters (`~47.2M` tokens)** — orders of magnitude beyond any single LLM context window.

Two earlier strategies exposed structural failure modes at this scale:

1. **Flat Exhaustive Triage + Cross-Doc QA (`run-20261222-071538-21e3`):**
   - Generated **`19,840` triage cards** across `2,600` docs, taking **`2,224.74s` (`37.1 min`)** and **`$2.65`**.
   - **Mega-issue duplicate collapse:** Without cross-folder entity canonicalization, 10 of 12 `RF-xx` headings in `red-flags-report.md` (`158,116` chars, `21` total findings = `12` RF + `9` CL) collapsed onto just 3 hot disputes: **6x Vistari Studios** (`RF-01`, `RF-02`, `RF-03`, `RF-07`, `RF-08`, `RF-09`; `164` mentions), **2x Northgate/Summit** (`RF-10`, `RF-12`), and **2x Antitrust MDL No. 3081** (`RF-04`, `RF-05`).
   - Result: `4/4` programmatic checks passed, but **`0/25` (`0.0%`)** on `eval_slice=25` due to drowned domain coverage and fragmented/broken anchor extraction.

2. **Top-K Diverse Beam Search (`run-20261222-101057-b95e`, `run-20261222-102929-b965` — removed):**
   - Sampled a tiny subset of docs per run (`<2%` corpus recall), producing `17` findings in `304.52–387.95s`.
   - Failed filename grounding (`citations_grounded`: `26/29 = 89.7%` and `26/31 = 83.9%`, yielding `3/4` programmatic checks) and achieved only **`5/25` (`20.0%`)** and **`3/25` (`12.0%`)** on `eval_slice=25`.

### Zero-Leakage Strategy Routing (`strategy_router.py` & `adapters.py`)

[`strategy_router.py`](file:///Users/dc/dealroom/dealroom_harness/pipelines/strategy_router.py) inspects **strictly `documents_dir` filesystem topology** (`doc_count`, byte size, folder entropy/Gini, `.xlsx`/`.eml`/text ratios — skipping `task.json` explicitly) and routes inside [`adapters.py`](file:///Users/dc/dealroom/dealroom_harness/adapters.py#L290-L420):

| Corpus Profile | Threshold | Selected Strategy | Confidence | Why |
| :--- | :--- | :--- | :--- | :--- |
| Small room (e.g., Ridgeline `corporate-ma/review-data-room-red-flag-review`, `13` docs, `0.57 MB`) | `doc_count <= 50` (`SMALL_ROOM_DOC_LIMIT`) | `flat_exhaustive` (untouched) | `0.98` | Exhaustive triage + Cross-Doc QA covers 100% of docs at negligible cost (`max_qa_questions=40`, `use_trigger_filter=False`; adapter applies `55` cap when `len(docs) <= 50`). |
| Tier-2 VDR (all 11 `diligence/*` tasks, `2,600–4,061` docs) | `doc_count > 50` | `matter_dossier_audit` | `0.95` | 3-phase Deal Spine + 100% breadcrumb exhaustion → quota-protected subfolder structural diff & canonicalization → 6-point deep dossiers (`max_canonical_matters=28` tight budget, `45` default, `50` when `>= 3,300` docs). |
| Explicit override (`DEALROOM_STRATEGY=mcts`) | env override | `mcts` | — | Optional UCB1 tree exploration (`mcts_explorer.py`). |

**Live Corpus Scan (`python3 -m dealroom_harness.pipelines.strategy_router --all`):**

- `corporate-ma/review-data-room-red-flag-review`: `13` docs, `0.57 MB`, `1` folder, Gini `0.00`, `15.4%` `.xlsx`, `0.0%` `.eml` → **`flat_exhaustive`** (`0.98`)
- All 11 `diligence/*` rooms (`2,600–4,061` docs, `113.96–303.61 MB`, `11–21` folders, Gini `0.17–0.36`, `4.6%–34.3%` `.xlsx`, `2.5%–16.3%` `.eml`) → **`matter_dossier_audit`** (`0.95`)

> **Companion Package Note (`multiagent/`):** The repository also ships a standalone, zero-dependency Deal Team package at [`multiagent/`](file:///Users/dc/dealroom/multiagent/__init__.py) (pure Python 3.9+ stdlib, zero imports from `dealroom_harness`) implementing a hierarchical 3-tier team: `DealLeadAgent` (Deal Spine & Disclosure Schedule Charter) → 7 parallel tool-using `WorkstreamAgents` → `ManagingPartnerAgent` (cross-workstream canonicalization, QA & report writer). Its unit suite lives in `multiagent/tests/test_multiagent.py`.

---

## 2. 3-Phase (+ Phase 0) Architecture

[`dealroom_harness/pipelines/matter_dossier_audit.py`](file:///Users/dc/dealroom/dealroom_harness/pipelines/matter_dossier_audit.py) separates deterministic `$0` structural indexing from budgeted, checkpointed LLM passes. Every phase writes its own JSON artifact so any stage can be inspected offline or resumed independently (`--phase 0|1|2|3|all`).

```mermaid
flowchart TD
    VDR["VDR documents/ + SQLite BM25 Index<br/>(2,600 docs | 113.96 MB | 188.9M chars)"]
    VDR --> P0["Phase 0: $0 Deterministic Structural & Spine Indexer<br/>Core Spine Locator + DS Regex Index + Breadcrumb Inventory<br/>Sibling Boilerplate Factoring + .xlsx XML Profiler"]
    P0 --> A0["phase0_spine_index.json<br/>phase2_subfolder_digests.json (309.02x compression)"]

    A0 --> P1["Phase 1: aux_lm Deal Spine & 100% Breadcrumb Exhaustion<br/>Section-chunked 2.x agreements/bridges (<=18 chunks)<br/>Parallel batched .eml / .pptx / Minutes -> BreadcrumbLead"]
    P1 --> G1["Guardrail: verify_quote_in_text<br/>verbatim quote check per lead"]
    G1 --> A1["phase1_spine_and_breadcrumbs.json"]

    A1 --> P2["Phase 2: Quota-Protected Subfolder Audit<br/>1 aux_lm call per 2-level subfolder (49 calls)<br/>cross-referenced vs Deal Spine & Breadcrumb Leads"]
    A0 -.-> P2
    P2 --> C2["canonicalize_matter_tickets (Union-Find)<br/>>=70% deal-party boilerplate filter<br/>min_matters_per_domain quota protection"]
    C2 --> A2["phase2_canonical_matters.json"]

    A2 --> P3["Phase 3: Deep Multi-Doc & Python-Math Dossier Builder<br/>Matter Evidence Packet + matched DS + Python numeric check<br/>6-Point Deal-Spine Cross-Check via verify_lm"]
    A1 -.-> P3
    P3 --> G3["Zero-Hallucination Gate<br/>_clean_support + _verify_quotes + Jaccard dedup (0.55)"]
    G3 --> A3["phase3_matter_dossiers.json<br/>FindingRecord[] (RF-01.. / CL-01..)"]

    A3 --> DC["Deliverable Compiler (adapters.py)<br/>Optional Part 2 Confirmatory Agent + verify_findings_register<br/>red-flags-report.md"]
```

### Phase-by-Phase Specification

| Phase | Mode / LM Role | Inputs | Outputs / Checkpoint Artifact | Key Guardrails & Mechanics |
| :--- | :--- | :--- | :--- | :--- |
| **Phase 0** | `$0` Pure Python (no LLM) | `DocRecord[]` + optional `documents_dir` | `phase0_spine_index.json`, `phase2_subfolder_digests.json` | Core Deal Spine scorer (`score >= 50`, top `12`), Disclosure Schedule regex/entity/dollar/carve-out parser, 100% breadcrumb selector (`.eml`/`.msg`, `.pptx`/`.ppt`, `1.2` / `minutes` / `committee`), sibling boilerplate factoring (`_UnionFind` on 2-token stem prefix or `>= 2` shared normalized lines), and `.xlsx` profiler (`openpyxl` fast-path → pure-stdlib `tools.xlsx_tools.parse_workbook` → `DocRecord.sheets` → `[Sheet: ... | R...]` text fallback) checking Excel error tokens and `=SUM(...)` vs. cached value mismatches (`max(1.0, |total| * 0.005)` tolerance). |
| **Phase 1** | `aux_lm` (`DEALROOM_AUX_MODEL`) | `core_docs` (up to `12`) + `100%` breadcrumb docs | `phase1_spine_and_breadcrumbs.json` | **1A/1B:** Section-chunks `2.x` agreements/LOI/bridges on `ARTICLE`/`Section`/`Schedule`/`EXHIBIT` boundaries (`spine_chunk_chars=8000`, `max_spine_chunks=18`), substituting compact summaries for DS docs already indexed in Phase 0. Extracts `indebtedness_net_debt`, `transaction_expenses`, `net_working_capital`, `caps_escrow_survival_rw`, `closing_conditions`, `key_thresholds`, and `material_definitions`. **1C:** Parallel batches (`breadcrumb_batch_size=4`, `breadcrumb_doc_chars=3200` via `_smart_window`, `max_workers=6`) across 100% of `.eml`/`.pptx`/Minutes producing `BreadcrumbLead`s (`BC-0001`…) checked by `verify_quote_in_text`. |
| **Phase 2** | `aux_lm` (`max_workers=6`) + deterministic Union-Find | `phase1` + `phase2_subfolder_digests.json` | `phase2_canonical_matters.json` | One independent `aux_lm` nomination pass per 2-level subfolder (`49` calls on `media-recap`), injecting compact Deal Spine (`<= 1,800` chars) + up to `10` matching Breadcrumb Leads + structural digest (`<= 14,000` chars). Resolves `primary_docs` strictly against `docs_by_id`. Runs **`canonicalize_matter_tickets`**: merges duplicate nominations sharing normalized `matter_slug`, `contract_or_docket_ids` (`len >= 6`), or non-boilerplate `entities` (`len >= 6` or multi-word). **Deal-party boilerplate filter (`_infer_deal_party_tokens`)**: strips tokens appearing in `>= 70%` of tickets **and** `>= 70%` of distinct top-level domains (min 4), so target/buyer names never over-merge unrelated issues while multi-folder disputes like *Vistari Studios* collapse into **1 canonical ticket** (verified in `test_canonicalization_collapses_vistari_duplicates_and_preserves_domains`). Reserves `min_matters_per_domain=1` per active top-level domain before filling up to `max_canonical_matters` (`45` default) by cross-folder corroboration & `log10(exposure_usd)` priority score. |
| **Phase 3** | `verify_lm` (`DEALROOM_SOLVER_MODEL`) | `phase1` + `phase2` + `docs_by_id` + `documents_dir` | `phase3_matter_dossiers.json` | Builds a grounded **Matter Evidence Packet** (`max_packet_chars=22,000`): attached `primary_docs` (up to `10`, re-profiling `.xlsx` live via `profile_workbook_doc`), linked `BreadcrumbLead` source docs, deterministic `match_disclosure_entries` (top `6`), Deal Spine summary, and a **Python-computed numeric check** (distinct figures, max magnitude, sum of positive cited figures with overlap warning). Prompts `verify_lm` for the **6-Point Deal-Spine Cross-Check**: (1) Quantified Exposure & Math, (2) Corroborating/Conflicting Docs, (3) Disclosure Schedule Status (`disclosed`/`understated`/`omitted`/`not_applicable`), (4) Accrual/Reserve Gap, (5) Merger Agreement Impact (Net Debt / NWC / Tx Expenses / Cap / Basket / Escrow / Survival / R&W), (6) Insurance & Remedy. Applies **zero-hallucination gates** (`_clean_support`, `_verify_quotes`) strictly against `seen_ids`/`docs_by_id`, title-token Jaccard dedup (`dedup_jaccard=0.55`), and assigns `RF-01…` / `CL-01…` IDs. |
| **Compiler** | Deterministic + optional Part 2 agent | `FindingRecord[]` + `docs_by_id` | `red-flags-report.md` | Inside `adapters.py`, optionally seeds `FindingsStore` for confirmatory agent checks (`use_confirmatory_agent=True`), runs `verify_findings_register`, and compiles final Markdown deliverables via `deliverable_compiler.py`. |

### Configuration Defaults (`MatterDossierConfig`)

| Field | Default | Env Override | Purpose |
| :--- | :---: | :--- | :--- |
| `spine_chunk_chars` / `max_spine_chunks` | `8,000` / `18` | — | Bounded section-chunking for core `2.x` deal docs |
| `breadcrumb_batch_size` / `breadcrumb_doc_chars` | `4` / `3,200` | `DEALROOM_BREADCRUMB_BATCH` | Docs per batched `.eml`/`.pptx`/Minutes call & smart-window cap |
| `max_workers` | `6` | `DEALROOM_CONCURRENCY` | ThreadPool concurrency (forced to `1` for `ScriptedLM`) |
| `max_digest_chars_per_subfolder` | `14,000` | — | Hard cap on each Phase-2 structural diff digest |
| `max_xlsx_profile_chars` / `max_xlsx_inspect_per_subfolder` | `3,800` / `20` | — | Per-workbook profile budget; overflow uses text fallback |
| `max_canonical_matters` / `min_matters_per_domain` | `45` / `1` | `DEALROOM_MAX_MATTERS`, `DEALROOM_MIN_PER_DOMAIN` | Cap on Phase-3 dossiers & per-domain quota floor |
| `max_packet_chars` / `dedup_jaccard` | `22,000` / `0.55` | — | Phase-3 Evidence Packet cap & final title dedup threshold |
| `use_disk_xlsx` | `True` | `--no-disk-xlsx` | Enables direct `.xlsx` XML formula/cached-value inspection |

### vLLM / Qwen3 Optimization & Fast-Fail Network Guard

Inspection of `.lm_cache/ledger.jsonl` revealed severe token-waste and latency pathology on Colab-hosted `Qwen/Qwen3-32B-AWQ`:

- Across the **last `20` `Qwen/Qwen3-32B-AWQ` calls** in `.lm_cache/ledger.jsonl`, **`11/20` (`55%`)** spent **100% of `completion_tokens` inside `<think>...</think>`** (`completion_tokens == reasoning_tokens`), leaving zero visible JSON output while stalling for **`37.3–112.2s` per call**.
- Across all **`140` `solver/diligence__media-recap`** Qwen3 calls, **`140/140`** emitted `<think>` blocks and **`67/140` (`47.9%`)** had `completion_tokens == reasoning_tokens`.
- Across all **`1,268` Qwen3-32B-AWQ** ledger records (`1,040` Ridgeline + `140` `media-recap` + `88` triage/judge/show), **`919`** had `has_thinking=True`, **`414`** had `completion_tokens == reasoning_tokens`, and **`7`** hit `finish_reason="length"` (`66.4–77.4s`, avg `71.8s`).

**Fixes applied:**
1. **`chat_template_kwargs: {"enable_thinking": false}` ([`llm.py` L465-L475](file:///Users/dc/dealroom/dealroom_harness/llm.py#L465-L475)):** Automatically injected when calling non-hosted custom/vLLM endpoints (`base_url` not matching `fireworks.ai`, `deepseek.com`, `openrouter.ai`, `openai.com`) serving `qwen3` models — unless `DEALROOM_ENABLE_THINKING` is explicitly enabled (`1/true/yes/on`) or the role is `"judge"` without `reasoning_effort="none"`. Includes an HTTP 400 fallback stripping `chat_template_kwargs` / `reasoning_effort` for strict OpenAI-compatible servers ([`llm.py` L499-L504](file:///Users/dc/dealroom/dealroom_harness/llm.py#L499-L504)).
2. **Inline `<think>` token estimation ([`llm.py` L556-L563](file:///Users/dc/dealroom/dealroom_harness/llm.py#L556-L563)):** Estimates `reasoning_tokens` from `split_thinking()` when vLLM omits `completion_tokens_details.reasoning_tokens`, preventing hidden token burn in ledger audits.
3. **Fast-fail network/key error propagation ([`matter_dossier_audit.py` L778-L792](file:///Users/dc/dealroom/dealroom_harness/pipelines/matter_dossier_audit.py#L778-L792)):** `_safe_lm_call` gracefully captures `BudgetExceeded` and `OutputTruncated` (preserving partial text), while **re-raising** fatal `RuntimeError` messages containing `"LLM network error"` or `"No LLM API key"` so expired tunnels (e.g., `trycloudflare.com` `NXDOMAIN`) fail immediately instead of burning through 49+ silent empty subfolder calls.

---

## 3. Performance & Run Results Tables

### Table A — Strategy & Historical Run Comparison on `diligence/media-recap` (`eval_slice=25`)

| Run ID | Strategy | Artifacts / Coverage | Runtime (`s`) | New Spend (`USD`) | Programmatic Checks | `eval_slice=25` Score | Key Failure / Outcome |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `run-20261222-071538-21e3` | Flat Triage + Cross-Doc QA | `19,840` triage items → `21` findings (`12` RF + `9` CL), `158,116` chars | `2,224.74` | `$2.65` (`$2.648`) | `4/4` (`107/107` cites grounded) | **`0/25` (`0.0%`)** | Severe duplicate collapse: 6× Vistari (`RF-01/02/03/07/08/09`), 2× Northgate (`RF-10/12`), 2× Antitrust MDL (`RF-04/05`); broken anchor JSON context. |
| `run-20261222-101057-b95e` | Diverse Beam Search *(removed)* | `0` triage → `17` findings, `34,248` chars | `387.95` | `$0.00` | `3/4` (`26/29` = `89.7%` cites) | **`5/25` (`20.0%`)** | `<2%` corpus recall; 3 invalid filenames (`2024.docx`, `Group.docx`, `june-30-2024-legal-accrual.xlsx`). |
| `run-20261222-102929-b965` | Diverse Beam Search *(removed)* | `0` triage → `17` findings, `36,158` chars | `304.52` | `$0.00` | `3/4` (`26/31` = `83.9%` cites) | **`3/25` (`12.0%`)** | `<2%` corpus recall; 5 invalid filenames (`Log.xlsx`, `Sheet.xlsx`, `5.0...c-005/006/008.xlsx`). |
| `multiagent-20261222-093940` | Standalone `multiagent` Deal Team (`--eval-slice 25`) | `0` triage → `12` findings (`12` RF + `0` CL), `43,491` bytes; `58` agent turns | `258.45` (excl. judging) | N/A (not in harness ledger) | N/A (own judge only) | **`1/25` (`4.0%`)** | Passed: `C-006` (C2 retention-pool add-back reduction). 6 of 7 specialists hit the turn limit. FY2023 adjusted OIBDA reported as understated by `$398M`; rubric expects a `$303M` overstatement. Scored by `multiagent/judge.py`, not the harness judge. |
| `single-shot-20261222-103858` | Standalone `multiagent` `single-shot` (Wave 1; latency abort) | `26` targets selected → `7` solver calls (`1` charter + `6` targets) → `6` findings (`6` RF + `0` CL, `0` cleared), `19,196` bytes | `184.52` (`14.62` P0 + `169.90` solver; `65.00` judge) | N/A (local Qwen3-32B-AWQ) | N/A (own judge only) | **`3/25` (`12.0%`)** | Passed: `C-001` (C0 FY2023 adjusted OIBDA overstatement), `C-006` (C2 retention-pool add-back reduction), `C-008` (C3 StreamOne amortization-policy impact). Aborted early (`aborted_on_latency=True`; avg `87.93s`, max `125.34s`). Scored by `multiagent/judge.py`. |
| `single-shot-20261222-105417` | Standalone `multiagent` `single-shot` (Full, `--concurrency 3`, `--eval-slice 25`) | `26` targets selected → `27` solver calls (`1` charter + `26` targets; `23` completed, `2` `invalid_json`, `1` `RuntimeError`) → `23` RF (from `26` raw) + `2` cleared, `72,064` bytes | `607.79` (`14.76` P0 + `593.02` solver; `219.21` judge; `827.00` total) | N/A (local Qwen3-32B-AWQ) | N/A (own judge only) | **`4/25` (`16.0%`)** | Passed: `C-006` (C2 retention-pool add-back reduction), `C-008` (C3 StreamOne amortization-policy impact), `C-010` (C4 StreamOne dedicated corporate costs), `C-019` (C8 top-three distributor concentration). Non-completed: `ss_01_2.x_retention_expense` (`invalid_json`, `125.5s`), `ss_12_4.5_financial` (`invalid_json`, `123.2s`), `ss_19_6.x_master_agreement` (`RuntimeError`, `125.8s`). Note: `$303M` appeared `1×` alongside `$408M` (`5×`), so judge flipped `C-001` to `False` vs. Wave 1 (`5/25` union across the two `single-shot` runs). Scored by `multiagent/judge.py`. |
| `runs/modular_check_media_recap` | **`matter_dossier_audit` (`--phase 0`)** | **`2,600/2,600` (`100%`)** indexed; `49` subfolders; `893/893` `.xlsx`; `309.02×` compression | **`26.07`** | **`$0.00`** | N/A (Phase 0 offline) | Pending Phase 1–3 | Ready for live Phase 1–3; pre-flight check caught expired Colab `trycloudflare.com` tunnel (`NXDOMAIN`) via `_safe_lm_call` fast-fail. |

*(Note: `$0.00` on beam runs reflects local/zero-priced `Qwen/Qwen3-32B-AWQ` ledger pricing `(0.0, 0.0)` per 1M tokens in `llm.py`.)*

---

### Table B — `matter_dossier_audit` Phase-0 (`$0`) Telemetry Summary on `diligence/media-recap`

Source: [`runs/modular_check_media_recap/phase0_spine_index.json`](file:///Users/dc/dealroom/runs/modular_check_media_recap/phase0_spine_index.json) (`101,968` bytes) and [`phase2_subfolder_digests.json`](file:///Users/dc/dealroom/runs/modular_check_media_recap/phase2_subfolder_digests.json) (`15,037,203` bytes).

| Metric | Exact Value | Notes |
| :--- | ---: | :--- |
| Total VDR Documents Indexed | `2,600` | `100%` coverage (`113.96 MB` on disk) |
| 2-Level Subfolders Digested | `49` | Across all `14` top-level folders (`1.0`–`14.0`) |
| Core Deal Spine Docs Auto-Located | `12` | Capped top-12 ranked (`score >= 50`) |
| Disclosure Schedules Indexed | `21` | `11` flagged `is_carveout_or_exception=True` |
| Breadcrumb Sources Enumerated | `448` | `280` `.eml`, `40` `.pptx`, `128` Minutes / `1.2` (`125` `.docx` + `3` `.xlsx`) |
| Raw Corpus Text (`orig_chars_total`) | `188,916,608` chars | `~47.2M` tokens at ~4 chars/token |
| Structural Digest Text (`digest_chars_total`) | `611,348` chars | `~152.8K` tokens across all 49 subfolder digests |
| **Overall Compression Ratio** | **`309.02×`** | `188,916,608 / 611,348` |
| Text Sibling Clusters Built | `652` | Deduplicates recurring contract/memo templates |
| Shared Boilerplate Lines Removed | `6,662` | Factored out prior to LLM nomination |
| `.xlsx` / `.csv` Workbooks Profiled | `893 / 893` | `579` `stdlib_xlsx` XML + `314` `text` fallback |
| Formula Error Tokens / SUM Mismatches | `0` | Clean cached values across inspected workbooks |
| Runtime (`duration_ms`) | `26,071.2 ms` (`26.07 s`) | Single-process pure Python stdlib |
| LLM Cost | **`$0.00`** | Zero API calls |

#### 12 Auto-Located Core Deal Spine Documents

1. `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/meridian-media-group-disclosure-schedules-to-agreement-and-plan-of-mer.docx`
2. `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/agreement-and-plan-of-merger-meridian-media-group-inc-july-8-2024.docx`
3. `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/coastline-stock-purchase-agreement-halcyon-pictures-holdings-and-coast.docx`
4. `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/tax-disclosure-schedule-q-a-filed-returns-and-tax-workpapers.eml`
5. `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/section-6-12-company-cash-retention-pool-allocation-schedule.xlsx`
6. `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/target-net-working-capital-definition-and-closing-adjustment-schedule.xlsx`
7. `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/trailing-twelve-month-working-capital-peg-support-schedule.xlsx`
8. `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/project-lighthouse-ltm-june-30-adjusted-oibda-bridge-and-transaction-e.pptx`
9. `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/net-working-capital-and-balance-sheet-detail-support-june-30-2024.xlsx`
10. `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/fy2024e-segment-budget-and-adjusted-oibda-bridge.xlsx`
11. `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/ltm-june-30-2024-adjusted-oibda-bridge-and-transaction-cost-addbacks.xlsx`
12. `4.0 Financial Reporting and Accounting/4.3 Adjusted OIBDA Forecasts and KPIs/broadcast-and-international-fy2023-segment-adjusted-oibda-bridge.xlsx`

#### 21 Deterministically Indexed Disclosure Schedules

All extracted from `meridian-media-group-disclosure-schedules-to-agreement-and-plan-of-mer.docx`:

| # | Schedule ID | Title | Carve-Out / Exception? | Chars |
| :---: | :--- | :--- | :---: | ---: |
| 1 | `Schedule 1.1` | Definitions and Net Working Capital Methodology / Purchase-Price Adjustment Schedule | Yes | `5,007` |
| 2 | `Schedule 2.4` | Retained / Disposed Coastline Assets | No | `71` |
| 3 | `Schedule 2.4(a)` | Retained Entity | No | `1,173` |
| 4 | `Schedule 2.4(b)` | Excluded Theatre Assets | Yes | `2,599` |
| 5 | `Schedule 2.4(c)` | No Transfer of Specified Title IDs | No | `2,687` |
| 6 | `Schedule 3.2` | Coastline Ownership of Company Securities | Yes | `670` |
| 7 | `Schedule 3.15(a)` | Owned IP Exceptions; Registered Marks | Yes | `3,099` |
| 8 | `Schedule 3.15(e)` | Open Source Software | Yes | `1,616` |
| 9 | `Schedule 3.16(e)` | WARN and Similar Laws | No | `244` |
| 10 | `Schedule 4.04(b)` | Third-Party Consents — Material Commercial Contracts | No | `1,070` |
| 11 | `Schedule 4.4` | Real Property / Landlord Consents | No | `931` |
| 12 | `Schedule 4.5(a)` | Capitalization | No | `2,151` |
| 13 | `Schedule 4.10` | Acquisition Earnouts and Contingent Consideration | No | `228` |
| 14 | `Schedule 4.10(b)` | StreamOne Earnout Accrual | Yes | `1,971` |
| 15 | `Schedule 4.15` | Proceedings | Yes | `2,435` |
| 16 | `Schedule 4.16` | Governmental Inquiries; Sanctions; Export Controls | Yes | `995` |
| 17 | `Schedule 4.17(a)` | Owned Real Property and Material Leased Real Property | No | `2,429` |
| 18 | `Schedule 4.22` | Related-Party Contracts | Yes | `805` |
| 19 | `Schedule 4.23` | Tax Matters Cross-Reference | No | `405` |
| 20 | `Schedule 6.12` | Company Cash Retention Pool | Yes | `1,190` |
| 21 | `Schedule 6.15(a)` | Landlord Estoppel Certificates | Yes | `8,810` |

---

### Table C — Per-Domain Compression & Coverage Across All 14 Top-Level Folders (`diligence/media-recap`)

Aggregated directly from [`runs/modular_check_media_recap/phase2_subfolder_digests.json`](file:///Users/dc/dealroom/runs/modular_check_media_recap/phase2_subfolder_digests.json) and disk file sizes under `dealroom_data/harvey-labs/tasks/diligence/media-recap/documents/`.

| Top-Level Folder | Subfolders | Docs | `.xlsx` Workbooks | Raw Size (MB / Chars) | Structural Digest Size (KB / Chars) | Compression Ratio (`×`) | Sibling Clusters / Boilerplate Lines Removed |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `1.0 Corporate Organization and Governance` | `3` | `177` | `13` | `8.67 MB` / `8,437,270` | `37.30 KB` / `38,190` | `220.93×` | `30` / `531` |
| `2.0 Transaction Documents and Signing Records` | `3` | `105` | `21` | `4.39 MB` / `5,455,483` | `31.96 KB` / `32,725` | `166.71×` | `43` / `339` |
| `3.0 Capitalization Securities and Equity Awards` | `2` | `92` | `31` | `4.54 MB` / `7,278,476` | `20.79 KB` / `21,288` | `341.91×` | `20` / `365` |
| `4.0 Financial Reporting and Accounting` | `6` | `349` | `288` | `11.05 MB` / `35,127,694` | `64.49 KB` / `66,039` | `531.92×` | `26` / `257` |
| `5.0 Debt Treasury and Financing` | `2` | `69` | `14` | `2.29 MB` / `3,768,560` | `22.89 KB` / `23,438` | `160.79×` | `20` / `102` |
| `6.0 Commercial Contracts and Revenue Relationships` | `5` | `309` | `132` | `10.11 MB` / `17,987,549` | `67.74 KB` / `69,362` | `259.33×` | `97` / `212` |
| `7.0 Content Rights Intellectual Property and Technology` | `4` | `293` | `81` | `15.42 MB` / `21,760,265` | `50.16 KB` / `51,367` | `423.62×` | `86` / `1,133` |
| `8.0 Employment Labor and Benefits` | `5` | `254` | `74` | `13.11 MB` / `22,004,229` | `56.45 KB` / `57,805` | `380.66×` | `52` / `960` |
| `9.0 Regulatory Filings and Government Inquiries` | `4` | `165` | `42` | `7.31 MB` / `9,921,194` | `48.63 KB` / `49,792` | `199.25×` | `51` / `516` |
| `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance` | `4` | `242` | `34` | `13.41 MB` / `16,739,893` | `54.29 KB` / `55,591` | `301.13×` | `91` / `655` |
| `11.0 Tax` | `4` | `219` | `117` | `10.34 MB` / `23,346,953` | `47.80 KB` / `48,950` | `476.96×` | `29` / `868` |
| `12.0 Real Estate Facilities and Environmental` | `3` | `149` | `24` | `5.87 MB` / `7,191,934` | `40.87 KB` / `41,847` | `171.86×` | `45` / `240` |
| `13.0 Litigation Claims and Legal Operations` | `3` | `139` | `14` | `5.92 MB` / `7,874,589` | `40.00 KB` / `40,957` | `192.26×` | `51` / `352` |
| `14.0 Insurance` | `1` | `38` | `8` | `1.53 MB` / `2,022,519` | `13.67 KB` / `13,997` | `144.50×` | `11` / `132` |
| **TOTAL (All 14 Domains)** | **`49`** | **`2,600`** | **`893`** | **`113.96 MB` / `188,916,608`** | **`597.02 KB` / `611,348`** | **`309.02×`** | **`652` / `6,662`** |

*(Digest KB uses binary KiB = `chars / 1,024`; compression ratios are exact `orig_chars / digest_chars`.)*

---

### Table D — Deterministic Test Suite & CLI Reference

#### Verified Offline Unit Test Suites (`$0`)

| Test Suite | Tests | Runtime | Status | Key Guarantees Covered |
| :--- | :---: | :---: | :---: | :--- |
| Full harness (`tests/`, incl. [`test_matter_dossier_audit.py`](file:///Users/dc/dealroom/tests/test_matter_dossier_audit.py) & `test_strategy_router.py`) | **`105`** | `3.63 s` | `OK` | Spine locator, Disclosure Schedule index, breadcrumb selector, section chunking, Phase-0 JSON export, sibling boilerplate factoring, stdlib `.xlsx` `SUM` mismatch & `#DIV/0!` detection, Vistari 6→1 canonicalization without over-merging Tax/Privacy/Debt, end-to-end Phases 1→2→3 hallucination stripping (`99.0 Fake/hallucinated-file.docx` removed), `BudgetExceeded` handling, and small/large VDR routing. |
| Standalone Deal Team (`multiagent/tests/test_multiagent.py`) | **`3`** | `0.04 s` | `OK` | Zero-dependency `multiagent` package tests (`DealLeadAgent`, `WorkstreamAgents`, `ManagingPartnerAgent`). |

#### CLI Commands

```bash
# 1. Zero-leakage topology scan across all Harvey Labs tasks ($0)
python3 -m dealroom_harness.pipelines.strategy_router --all

# 2. Run deterministic unit tests ($0)
python3 -m unittest discover -s tests
python3 -m unittest discover -s multiagent/tests

# 3. Phase 0 — $0 deterministic Spine, Disclosure Index & 49-subfolder digests
python3 -m dealroom_harness.pipelines.matter_dossier_audit \
  --documents-dir dealroom_data/harvey-labs/tasks/diligence/media-recap/documents \
  --output-dir runs/modular_check_media_recap \
  --phase 0

# 4. Phase 1 — Deal Spine extraction + 100% Breadcrumb Exhaustion (aux_lm)
python3 -m dealroom_harness.pipelines.matter_dossier_audit \
  --documents-dir dealroom_data/harvey-labs/tasks/diligence/media-recap/documents \
  --output-dir runs/modular_check_media_recap \
  --phase 1

# 5. Phase 2 — Quota-protected subfolder nomination & global canonicalization (aux_lm)
python3 -m dealroom_harness.pipelines.matter_dossier_audit \
  --documents-dir dealroom_data/harvey-labs/tasks/diligence/media-recap/documents \
  --output-dir runs/modular_check_media_recap \
  --phase 2

# 6. Phase 3 — Deep 6-point multi-doc & Python-math dossiers (verify_lm)
python3 -m dealroom_harness.pipelines.matter_dossier_audit \
  --documents-dir dealroom_data/harvey-labs/tasks/diligence/media-recap/documents \
  --output-dir runs/modular_check_media_recap \
  --phase 3

# 7. Run Phases 1 -> 2 -> 3 end-to-end (add --no-sqlite-index or --no-disk-xlsx if needed)
python3 -m dealroom_harness.pipelines.matter_dossier_audit \
  --documents-dir dealroom_data/harvey-labs/tasks/diligence/media-recap/documents \
  --output-dir runs/modular_check_media_recap \
  --phase all

# 8. End-to-end zero-leakage evaluation on eval_slice=25 (auto-routes >50 docs to matter_dossier_audit)
python3 -m dealroom_harness.eval.runner \
  --task diligence/media-recap \
  --slice 25
```
