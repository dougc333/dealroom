# Dealroom Multi-Agent Architecture Plan: 100-Document Sharded VDR Review (`multiagent.md`)

**Pilot Target (1 VDR):** `dealroom_data/harvey-labs/tasks/diligence/rail-horizontal-merger` (*Atlantic & Allegheny Railway*, `4,061` documents across `21` top-level folders, `task.json` → `red-flags-report.md`)  
**Scale Target (Post-Pilot):** All 11 large Harvey Labs VDRs (`2,600–4,061` docs each; `~37,600` total documents per `search_strategy.md`)

---

## 1. Direct Answer: Should We Shard Into 100-Doc Folders & Replicate `task.json`?

**Short answer: Yes for parallel Map execution — with two critical modifications.**

Running multi-agent workers over `~100`-document shards is **significantly easier to debug, parallelize, cache, and resume** than running 7 monolithic workstream agents over `500–1,000` documents each. However, **naively copying `task.json` into 40 isolated 100-doc folders will fail on the highest-value M&A red flags** for three reasons:

1. **Cross-Folder Contradictions Are Invisible Inside Isolated Shards:**
   The most critical M&A red flags require joining facts across *different* folders:
   - *Debt prepayment premium* (`3. Debt & Capital Markets`) vs. *Net Debt definition* (`16. Merger Agreement`).
   - *Gradual contamination* (`10. Environmental`) vs. *Pollution policy exclusion* (`13. Insurance`).
   - *Pending lawsuit / union petition / regulatory NOV* (`12. Litigation`, `14. Labor`, `9. Regulatory`) vs. *omission from Disclosure Schedules* (`16. Merger Agreement`).
   - *Untransferred permit* (`9. Regulatory`) vs. *dormant subsidiary* (`1. Corporate`) vs. *unassigned lease* (`7. Real Property`).
2. **Never Replicate `task.json["criteria"]` (Zero-Leakage Rule):**
   `task.json` contains both the **task prompt** (`title`, `instructions`, `deliverables`) and the **evaluation rubric** (`criteria`). Replicating `criteria` into shard workers would contaminate the run. Only the **sanitized task instructions + a shared `DealSpineCharter`** should be replicated into each shard's `shard_task.json`.
3. **Deduplication & Noise Amplification:**
   41 independent shards emitting findings in isolation will produce `200–400` overlapping/fragmented findings, inconsistent severity scales, and false positives on standard boilerplate (distractors) unless governed by a shared deal charter and a global Cross-Link + Reducer pass.

### Architecture Comparison

| Dimension | Current 7-Seat Workstream (`multiagent/agents.py`) | Naive 100-Doc Folder Replication | **Recommended: Spine-First 100-Doc Map-Reduce + Cross-Linker** |
| :--- | :--- | :--- | :--- |
| **Docs per Worker** | 400–900 docs (context pressure) | ~100 docs (clean & bounded) | **~80–120 docs** (aligned to VDR subfolders) |
| **Fault Isolation & Resume** | Coarse (re-run whole workstream) | Granular (retry 1 shard) | **Granular** (retry 1 shard; disk-cached per shard) |
| **Cross-Folder Red Flags** | Partial (via global `search_vdr`) | **Broken** (shards are blind to each other) | **Solved** (Shared `DealSpineCharter` + `cross_links_out[]` + Phase 2 Cross-Link Verifier) |
| **Zero-Leakage Compliance** | Yes | Risk if raw `task.json` copied | **Yes** (`shard_task.json` strips `criteria`) |
| **Distractor / Noise Control** | Medium | Poor (41× false positives) | **High** (Charter materiality thresholds + Reducer dedup + quote verification) |

---

## 2. Recommended Architecture (4-Phase Spine-First Map-Reduce)

```mermaid
flowchart TD
    subgraph P0["Phase 0: $0 Pre-Index, Deal Spine & Shard Materialization"]
        Idx["0a. Deterministic VDR Indexer ($0)<br/>Manifest + BM25 + .xlsx Profiles + Disclosure Index"]
        Lead["0b. DealLead Agent (1 Agent)<br/>Reads Folder 16 (Merger Agmt / LOI / Schedules) + Fin Summary<br/>Publishes DealSpineCharter"]
        Split["0c. Semantic Sharder ($0)<br/>Splits 21 Folders -> ~41 Shards (~80-120 docs each)<br/>Writes sanitized shard_task.json per shard"]
    end

    subgraph P1["Phase 1: Parallel 100-Doc Shard Map (41 Workers, Concurrency 6-10)"]
        S1["Shard 01 Worker<br/>(Folder 1.1: ~100 docs)"]
        S2["Shard 02 Worker<br/>(Folder 1.2: ~100 docs)"]
        SN["Shard 41 Worker<br/>(Folder 21: 53 docs)"]
    end

    subgraph P2["Phase 2: Cross-Shard Graph Join & Verification"]
        Graph["2a. Deterministic Entity & Cross-Link Join ($0)<br/>Groups cross_links_out[] by entity, contract, permit, site, $"]
        XVer["2b. Targeted Cross-Link Verifier Agents<br/>15-30 focused cross-folder checks using global search_vdr"]
    end

    subgraph P3["Phase 3: Global Reducer, Provenance Gate & Final Report"]
        Red["3a. Managing Partner Reducer Agent<br/>Dedups findings, filters distractors, ranks Top Critical Issues"]
        Gate["3b. $0 Exact-Quote Provenance Gate<br/>verify_quote_exact() across VDR"]
        Out["Final Deliverable: red-flags-report.md<br/>(+ Offline Eval vs original task.json criteria)"]
    end

    Idx --> Lead --> Split
    Split --> S1 & S2 & SN
    S1 & S2 & SN -->|"local_findings[] + cross_links_out[]"| Graph
    Graph --> XVer --> Red --> Gate --> Out
```

---

## 3. Pilot VDR Breakdown: `rail-horizontal-merger` (`4,061` Docs → `41` Shards)

Instead of slicing `4,061` documents arbitrarily by filename, **Phase 0c partitions along existing VDR folder/subfolder boundaries** targeting `~80–120` documents per shard so related contracts, amendments, and emails stay together:

| Top-Level VDR Folder | Docs | Target Shards (~100 docs) | Notes |
| :--- | ---: | ---: | :--- |
| `16. Merger Agreement & Transaction Documents` | 59 | **1** *(Phase 0 Spine)* | Read first by `DealLeadAgent` to generate `DealSpineCharter` & Disclosure Schedule index |
| `2. Financial Information` | 406 | **4** | Split by subfolder (Audited FS, QofE/EBITDA, Projections, Working Capital) |
| `14. Labor & Employment` | 392 | **4** | Split by subfolder (Exec Comp/CoC, Unions/CBAs, Benefits/ERISA, Workforce) |
| `1. Corporate Organization & Governance` | 386 | **4** | Split by subfolder (Board Minutes, Charter/Bylaws, Subsidiaries, Cap Table) |
| `5. Material Contracts  Commercial` | 323 | **3** | Split by customer tier / contract type |
| `12. Litigation & Claims` | 302 | **3** | Split by active litigation, regulatory claims, settled/threatened |
| `10. Environmental` | 292 | **3** | Split by ESAs/remediation, permits, agency correspondence |
| `7. Real Property & Right-of-Way` | 290 | **3** | Split by owned property, leases, easements/ROW |
| `9. Regulatory & Government` | 269 | **3** | Split by FRA/STB/EPA filings, permits, audits |
| `3. Debt & Capital Markets` | 231 | **2** | Split by credit agreements/indentures vs. compliance/schedules |
| `11. Safety & Operations` | 212 | **2** | Split by incident reports vs. safety audits |
| `4. Tax` | 149 | **2** | Split by returns/provisions (ASC 740) vs. audits/correspondence |
| `6. Material Contracts  Supply & Procurement` | 134 | **1–2** | Keep intact or split into 2 (~67 docs each) |
| `15. Intellectual Property & Technology` | 133 | **1–2** | Keep intact or split into 2 (IP/Trademarks vs. IT/Cyber) |
| `8. Equipment & Rolling Stock` | 107 | **1** | Natural 1-shard fit |
| `19. Investor Relations & Public Information` | 91 | **1** | Natural 1-shard fit |
| `20. Capital Expenditure & Projects` | 75 | **1** | Natural 1-shard fit |
| `13. Insurance` | 58 | **1** | Natural 1-shard fit (high cross-link value with Folders 10, 11, 12) |
| `21. Miscellaneous` | 53 | **1** | Natural 1-shard fit |
| `17. Change-of-Control & Consents` | 53 | **1** | Natural 1-shard fit (high cross-link value with Folders 3, 5, 7, 9) |
| `18. Prior Acquisitions & Divestitures` | 46 | **1** | Natural 1-shard fit |
| **Total** | **4,061** | **~41 Shards** | **Avg ~99 docs/shard** |

---

## 4. What Gets Replicated Into Each Shard (`shard_task.json`)

Every shard directory (`runs/rail-horizontal-merger/shards/shard_001/` … `shard_041/`) receives a self-contained `shard_task.json` generated at `$0` by Phase 0:

1. **Sanitized Deal Prompt (from `task.json`, NO `criteria`):**
   - `vdr_id`, `title`, `instructions`, `deliverables`, `tags`.
2. **Authoritative `DealSpineCharter` (broadcast from Phase 0 `DealLeadAgent`):**
   - Deal structure (merger vs. stock vs. asset), Buyer/Target, EV/Purchase Price, Net Debt definition, NWC peg, Transaction Expenses definition, Escrow/Cap/Survival, Materiality threshold (`$`), and `priority_watch_items[]`.
3. **Compact Disclosure Schedule Index (`$0` deterministic summary):**
   - List of disclosed schedule IDs, entities, and dollar figures from Folder 16 so a shard worker can immediately spot **undisclosed** liabilities or **under-accrued** matters.
4. **Local Shard Scope & `$0` Pre-Digest:**
   - Exact list of `~100` `doc_id`s owned by this shard.
   - `$0` `SubfolderDigest` (file list, `.xlsx` sheet/anomaly summaries, `.eml` headers/subjects, structural diffs for template-heavy folders so the worker skips 80 redundant identical templates and reads only outliers).

---

## 5. How Each Agent Phase Works (and Minimizes LLM Calls)

### Phase 0: `$0` Pre-Index & Deal Spine (`~4–6` LLM calls total)
- Reuses existing `dealroom_harness` / `multiagent/corpus.py` `$0` tooling:
  - Builds full-VDR BM25 index (`indexes/`), `.xlsx` structural profiles, `.eml`/minutes breadcrumb list, and Disclosure Schedule table.
- Runs `DealLeadAgent` (`lead_max_turns = 4`) on Folder 16 + top-level financial summary to publish `DealSpineCharter`.
- Materializes the `41` `shard_task.json` files on disk.

### Phase 1: Parallel 100-Doc Shard Workers (`~2–4` LLM calls per shard → `~100–160` calls total)
- Runs `6–10` Shard Workers concurrently (managed via Temporal or bounded `ThreadPoolExecutor` with `.lm_cache/` disk caching).
- **Zero-LLM Triage Inside Every Shard:**
  - Before making its first LLM call, each shard receives its `$0` `SubfolderDigest`: template-grouped filenames, `.xlsx` numeric anomaly flags, `.eml`/memo subjects, and keyword hits (e.g., `change of control`, `consent`, `NOV`, `penalty`, `uninsured`, `exclusion`, `omitted`, `dispute`, `NLRB`, `audit`, `prepayment`).
  - The Shard Worker **never reads all 100 docs verbatim** — it triages the digest in Turn 1, then makes targeted `read_document` / `inspect_excel` calls on the top `8–15` high-signal/outlier documents over `2–4` turns.
- **Dual Output Contract (saved as `shard_XXX_output.json`):**
  1. `local_findings[]`: structured red flags (title, category, severity, estimated `$` exposure, exact verbatim quote + `doc_id`, recommended action).
  2. `cross_links_out[]`: lightweight structured pointers for anything that depends on another folder:
     - `{"source_shard", "source_doc_id", "entity_or_topic", "target_domain_hint", "question_to_verify", "dollar_hint"}`.
  3. `cleared_items[]`: items checked and confirmed standard/non-material (prevents downstream distractors).

### Phase 2: Cross-Shard Reconciliation & Verification (`~15–30` LLM calls total)
- **Step 2a (`$0` Graph Join):** Collects all `cross_links_out[]` + `local_findings[]` across the 41 shards and clusters them deterministically by normalized entity name, permit/contract/case number, facility name, and dollar amount.
- **Step 2b (Targeted Cross-Link Verifier Agents):**
  - Ranks the top `15–30` highest-materiality unresolved cross-folder links (e.g., Insurance ↔ Environmental, Debt ↔ Merger Agreement, Litigation/Regulatory ↔ Disclosure Schedules, Leases ↔ Permits ↔ Subsidiaries).
  - Each Verifier Agent gets global read-only access (`search_vdr`, `read_document`, `inspect_excel`, `check_disclosure_schedule`) with a tight `3-turn` budget to confirm the contradiction or clear it.

### Phase 3: Managing Partner Reducer & Provenance Gate (`~3–5` LLM calls total)
- **Step 3a (Deduplication & Synthesis):** Merges all `local_findings[]` + verified Phase 2 cross-folder findings, collapses duplicates (`dedup_jaccard` + entity clustering), reconciles severity ratings against the `DealSpineCharter` materiality threshold, and drafts the unified `red-flags-report.md` (Executive Summary with Top Critical Findings, Risk Category sections, Cleared/Non-Issues section).
- **Step 3b (`$0` Exact-Quote Provenance Gate):** Runs `multiagent/corpus.py::verify_quote_exact()` on every cited quote and `doc_id` before finalizing the report; any ungrounded claim is stripped or sent for a single targeted re-check.
- **Step 3c (Offline Evaluation):** Runs `multiagent/judge.py` against the original `task.json` `criteria` *only after* `red-flags-report.md` is finalized.

---

## 6. Estimated Volume, Latency & Budget (1 VDR Pilot: `rail-horizontal-merger`)

| Phase | Units | LLM Calls | Model Tier | Est. Cost (USD) |
| :--- | :--- | ---: | :--- | ---: |
| **Phase 0:** `$0` Index + Deal Spine + 41 Shards | 4,061 docs | 4–6 | Strong reasoning (`gemini-2.5-pro` / `deepseek-chat`) | `~$0.15–$0.30` |
| **Phase 1:** 41 × 100-Doc Shard Workers | 41 shards | 100–160 | Fast/cheap (`deepseek-chat` / `gemini-2.5-flash`) | `~$0.80–$1.80` |
| **Phase 2:** Cross-Shard Link Verifiers | 15–30 links | 30–60 | Strong reasoning (`gemini-2.5-pro` / `deepseek-chat`) | `~$0.50–$1.20` |
| **Phase 3:** Managing Partner Reducer + Quote Gate | 1 VDR report | 3–5 | Strong reasoning (`gemini-2.5-pro`) | `~$0.25–$0.50` |
| **Total (1 VDR, 4,061 docs)** | **41 shards** | **~140–230 calls** | **Tiered + `.lm_cache/`** | **~\$1.70–\$3.80** |

*(With `concurrency = 8`, wall-clock runtime for all 41 shards + cross-linking + synthesis is ~5–10 minutes, and every shard checkpoint is cached on disk so rerunning Phase 2 or Phase 3 costs `<$1`.)*

---

## 7. Phased Rollout Starting with 1 VDR

1. **Step 1 — 3-Shard Smoke Test on `rail-horizontal-merger` (`~300` docs, `<$0.30`):**
   - Run Phase 0 on Folder `16. Merger Agreement` (`59` docs) to validate `DealSpineCharter` + Disclosure Schedule index.
   - Run Phase 1 on 3 high-cross-link shards: `13. Insurance` (`58` docs), `17. Change-of-Control & Consents` (`53` docs), and 1 shard of `10. Environmental` (`~100` docs).
   - Verify that `shard_task.json` has zero `criteria` leakage and that `cross_links_out[]` cleanly emits cross-folder pointers between Environmental, Insurance, and Merger Agreement.
2. **Step 2 — Full 41-Shard Pilot on `rail-horizontal-merger` (`4,061` docs, `~$2–$4`):**
   - Run all 41 shards → Phase 2 Cross-Link Verifier → Phase 3 Reducer → `red-flags-report.md`.
   - Score once against `rail-horizontal-merger/task.json` via `multiagent/judge.py` and compare recall, precision, distractor rate, and cost directly against the existing 7-workstream `multiagent/agents.py` and `matter_dossier_audit.py` baselines.
3. **Step 3 — Ablation & Tuning Before Scaling to Remaining 10 VDRs:**
   - Inspect missed criteria from Step 2 and classify each miss as: *(a) missed inside shard*, *(b) missed cross-folder link*, or *(c) dropped by reducer*.
   - Tune shard digesting and cross-link rules until 1 VDR hits target recall/cost, then replicate the exact same Phase 0–3 pipeline across the other 10 large VDRs in `search_strategy.md`.
