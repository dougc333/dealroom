# Phase 6: Answers to Evidence — Implementation Plan

> Tasks are done one at a time, in order. Each ends with a **Review** step that is checked before the next task starts. Steps use checkboxes (`- [ ]`) to track progress. Claude writes all code and tests; each piece is explained before moving on (dev-com-lucca plugin: `modo-dev` + `professor`).

**Goal:** Measure whether the graph helps. Ask the same questions to a plain RAG agent (tool 1 only) and to the GraphRAG agent (all four tools), score both against answers taken from the CUAD annotations, and check whether each cited passage supports what the answer claims. All runs are recorded as LangSmith experiments, and the results table is written.

**Architecture:**
- A new `evaluation/golden.py` builds the golden set from `master_clauses.csv`. Its answers come from CUAD, never from our graph, so the graph is not graded against itself.
- `agent/agent.py` gets a plain RAG variant: the same model and the same structured answer, with `search_chunks` as its only tool.
- `evaluation/scoring.py` scores in plain Python every answer it can: counts, lists, laws, dates and yes/no.
- Claude subagents judge the rest: answers written in free text, and whether each cited quote supports its claim. No OpenAI judge.
- `scripts/evaluate.py` uploads the golden set as a LangSmith dataset and runs one experiment per system with `langsmith.evaluate`. The Python scores are evaluators. The subagents' verdicts are added to the same experiment rows as LangSmith feedback.

**Tech Stack:** what phase 5 installed (`langsmith`, `langchain-openai`, `deepagents`). No new dependency is expected.

**Spec:** `docs/spec.md` (sections 8.3, 9 phase 6, 9.1)

## Global Constraints

- **Done when** (spec 9, phase 6): "Both systems scored in LangSmith; results table written".
- **Same conditions for both systems:** the same LLM (`LLM_MODEL`, `temperature=0`), the same questions and the same limits (12 steps, 60 s). The only difference is the tools.
- **Golden answers come from CUAD annotations.** For counts and lists, a question is correct only on an exact match.
- **The golden set is frozen before the first scored run.** The first full run is the honest score. Every fix made after it is reported as a second run, next to the first run's numbers, which are never replaced. This is the overfitting rule from phase 5.
- **Only the agents call OpenAI.** Their answers are what is measured. Scoring costs nothing on the OpenAI bill: Python, or Claude subagents.
- **Unit tests run offline,** with a fake LLM for the agent. Anything that calls OpenAI, Neo4j, OpenArch or LangSmith is marked `integration`, and each paid run states its cost first.
- **The repository is in English only.**

## Cost estimate (gpt-5.4-mini, agents only)

Measured in phase 5: about US$ 0.017 per question answered by the agent.

| Run | Answers | OpenAI cost |
|---|---|---|
| Dry run: 5 questions × 2 systems | 10 | ~US$ 0.17 |
| First full run: 40 questions × 2 systems | 80 | ~US$ 1.36 |
| `k` tuning: 20 single-passage questions × k = 3 and 10 | 40 | ~US$ 0.50 |
| Second full run, after the fixes | 80 | ~US$ 1.36 |
| **Phase total** | | **~US$ 3.40** |

At most two full runs. Each run is announced with its cost before it starts. The subagent scoring uses the user's Claude usage, not the OpenAI bill.

## Review Focus

1. **A golden answer that is wrong because CUAD is wrong or ambiguous.** For example, a party name written two ways, or a date only in the PDF title. Expected: a hand check of 10 questions against the contract text (Task 1). Ambiguous questions are dropped and listed with the reason, not silently fixed.
2. **A subagent judge that is too lenient or too strict.** Expected: its verdicts are checked against my labels and the user's on about 15 answers before the full run (Task 3). The agreement is reported. A subagent gets the question, the golden answer, the agent's answer and its sources, but never the other system's answer or my opinion.
3. **A right answer worded differently** ("New York" vs "the laws of the State of New York"). Expected: correct for the free-text judge. For a count, only the number matters.
4. **A question the GraphRAG agent cannot answer by design** (the exclusivity limit of phase 5). Expected: it is scored as wrong and named in the results, not removed from the set.
5. **The plain RAG agent seeing tools it should not have.** Expected: a test shows that it receives exactly one tool (Task 2).
6. **A failed or timed-out run** (504, 503). Expected: it counts as wrong and is logged with its error. It is not retried until it passes.

## Decisions taken before Task 1 (proposed; the user confirms at the plan review)

- **D1. The golden set is generated, not written by hand.** A script reads the CUAD annotations of our 30 contracts and writes the questions and answers, as spec 8.3 says.
  - **Single-passage questions,** about one named contract:
    - its governing law;
    - its agreement or effective date;
    - its expiration date;
    - its parties;
    - "does it have a <clause> clause?"
  - **Cross-document questions:**
    - how many contracts, or which ones, are governed by law L;
    - which contracts party P signed;
    - how many of P's contracts have clause C;
    - which parties are in a contract with clause C.

  About 20 questions per group. They are chosen by a fixed seed, so that each question type and each company of the subset appears.
- **D2. Ask the agents directly, not through the API.** The evaluation calls `build_agent` in the same process. This saves the HTTP round trip, and LangSmith links each experiment row to its trace. The API was already tested in phase 5.
- **D3. Plain RAG uses the same agent code with one tool.** The prompt drops the rules about the other three tools and keeps the rest: cite word for word, and say "not found" when nothing fits. The source check stays on for both systems.
- **D4. Scoring, with no OpenAI judge.**
  - **In Python:** counts, lists, laws, dates and yes/no. Python finds the number, the names, the date or the yes/no in the answer, normalized as in phase 3 (`party_key`, `jurisdiction_name`), and compares it with the golden answer. A count or a list is correct only on an exact match.
  - **By Claude subagents:** an answer Python cannot read, and every free-text answer. A subagent says correct or incorrect against the golden answer, with a one-line reason.
  - **Source quality** (measurement 3): for each kept source, a subagent says whether the quote supports the claim it is cited for. The score is the share of supported sources.
  - **How the verdicts reach LangSmith:** the subagents write their verdicts to a JSON file. `evaluate.py --feedback` adds them to the experiment rows as feedback.
  - **What this costs us:** rerunning the evaluation is not one command, because the subagent step is run again by hand. In exchange, scoring costs nothing on the OpenAI bill.
- **D5. Results are a table in `docs/evaluation/phase-6-results.md`.** It shows, per group and per system:
  - correct answers;
  - supported sources;
  - errors and timeouts;
  - cost and tokens.

  It links the LangSmith experiments. The README table is phase 8.

---

### Task 1: The golden set

**Files:**
- Create: `src/contract_graphrag/evaluation/golden.py`, `tests/unit/test_golden.py`, `docs/evaluation/golden-set.jsonl` (committed, frozen after the Review)

- [x] **Step 1:** Write the tests for one question builder per type, on CUAD rows written in the test. They cover:
  - the answer;
  - the question text naming the contract without ambiguity (the two Excite sponsorships);
  - a missing CUAD answer, which makes no question.
- [x] **Step 2:** Build the questions and the selection with a fixed seed. Write the JSONL with `id`, `group`, `type`, `question`, `answer`, `answer_kind` (`text`, `count`, `list`, `yes_no`) and the contract `doc_id`s behind the answer.
- [x] **Review:** the user read a sample; I checked 10 answers by hand against the contract text. Found on the first generated set and fixed, each with a test: a wrong possessive ("Services's"); counts were mostly 0, so zero and non-zero now alternate like yes/no; a list of about 15 parties is luck to match exactly, so `parties_with_clause` keeps lists of at most 8; lists of contracts get their own answer kind (`contracts`), judged by the subagents, because the agent cites document titles, not our names. Hand check: 9 of 10 right (Pennsylvania law in the first Federated amendment and the power of attorney; VerticalNet-Converge ends March 31, 2003; CyberShop is New York law, dated March 31, 1998; Anti-Assignment in LeadersOnline; Minimum Commitment in Bellring amendment 1; no insurance clause in the four Federated documents; one Cardlytics affiliate licence; New York 2 and Pennsylvania 8 contracts). Dropped (in `EXCLUDED`): the Baidu-Leju expiration, which CUAD computed from an expected launch date. Its replacement, the NetGrocer expiration, ends "the later of December 15, 1999 or" the delivery of the guaranteed impressions: kept, with CUAD's date as the answer. The set is frozen: 40 questions, 20 per group, from 1,500 candidates.
- [x] **Step 3: Commit** `feat(eval): golden set from the CUAD annotations`

### Task 2: The plain RAG baseline

**Files:**
- Modify: `src/contract_graphrag/agent/agent.py`, `src/contract_graphrag/agent/prompt.py`
- Test: `tests/unit/test_agent_baseline.py`

- [x] **Step 1:** Failing tests:
  - the baseline receives exactly the `search_chunks` tool;
  - its prompt does not name the other tools;
  - its answer has the same shape as GraphRAG's and goes through the same source check.
- [x] **Step 2:** `build_agent(..., tools=...)` and a prompt variant.
- [x] **Review:** compare both prompts side by side. Done: the answering rules are the same text (a test checks it), except the filter_contracts quote rule; for counts the baseline is told to search and count distinct doc_ids, its best strategy. Its search_chunks has the same arguments and a description without the sentence naming the other tools. The GraphRAG prompt is unchanged.
- [x] **Step 3: Commit** `feat(agent): a plain RAG baseline with one tool`

### Task 3: Scoring

**Files:**
- Create: `src/contract_graphrag/evaluation/scoring.py`, `tests/unit/test_scoring.py`, `docs/evaluation/judge-instructions.md` (what each subagent is given and must answer)

- [x] **Step 1:** Failing tests for the Python scorers:
  - lists: the order does not matter, and an extra or a missing item is wrong;
  - names are normalized as in phase 3;
  - a count must be the same number;
  - dates are compared in any common format;
  - yes/no answers are read from the answer;
  - an answer Python cannot read goes to the subagents, and is not marked wrong;
  - source support is scored per source, and an answer with no source gets no score (not 100%).
- [x] **Step 2:** The scorers in the `langsmith.evaluate` evaluator shape, and the subagent instructions. The subagents' verdicts are written as JSON with a fixed shape: `{example_id, correct, reason}`, and per source `{supported, reason}`.
- [x] **Review (done after the Task 4 dry run, which gives the first real answers):** the dry run gave 10 answers (5 per system), not 15. The subagent judged the 6 that Python could not score and 14 sources; its verdicts matched my labels, written before reading them, on all 6 answers. Its three close calls (a contract named vaguely but counted, a quote from a schedule, a quote naming Bank of America without saying it is a party) were judged reasonably. Found and fixed with a test: Python marked correct an answer that hedged between the golden date and another one; several dates now go to the subagents, as several numbers do.
- [x] **Step 3: Commit** `feat(eval): scoring in Python and the subagent judge instructions`

### Task 4: The experiment runner and a dry run

**Files:**
- Create: `scripts/evaluate.py`; test `tests/unit/test_evaluate.py` for the pure parts

- [x] **Step 1:** Upload the golden set as a LangSmith dataset. The upload is idempotent: same name, same examples.
- [x] **Step 2:** `evaluate.py --system rag|graphrag [--limit N]` runs one experiment, named with the system, the model and the git commit. It records errors as wrong answers and saves the answers for the subagents. `evaluate.py --feedback <verdicts.json>` adds the subagents' verdicts to the experiment.
- [x] **Review (paid, about US$ 0.17):** a dry run on 5 questions for each system; the user checked both experiments in LangSmith (dataset compare view: correct 0.60 for both, source_support 1.00 GraphRAG and 0.75 plain RAG; GraphRAG about half the latency and tokens). Fixed: a limited run sorted the examples by id and took three "agreement_date" questions out of five; it now follows the golden-set order (`pick`). `create_feedback` takes `run_id` by name. Seen, not fixed (no tuning before the honest run): GraphRAG answered two agreement dates from the graph without reading the text ("the Effective Date", "not stated"), where plain RAG found both. Pending before the PR: LangSmith warns that this API key called one deprecated endpoint (it stops working on February 15, 2027); find which call and whether a newer `langsmith` fixes it (a dependency change, asked first). **Found:** our `create_feedback` named the run but not its experiment (`session_id`); langsmith 0.16.10 warns that this is deprecated, while `client.evaluate` already sends it. `--feedback` now takes `--experiments` and passes each run's experiment id; no dependency change. Checked read-only against run 2: all 80 runs mapped.
- [x] **Step 3: Commit** `feat(eval): LangSmith experiments for both systems`

### Task 5: First full run and the results table

**Files:**
- Create: `docs/evaluation/phase-6-results.md` (generated by `evaluate.py --report`)

- [x] **Step 1 (paid, about US$ 1.36):** a full run of both systems, then the subagent scoring. Done: it cost US$ 0.42 by LangSmith (plain RAG 0.33, GraphRAG 0.09). 68 answers or sources went to four subagent judges, shuffled and without the system name; 79 feedback items were added.
- [x] **Step 2:** The report: the table of D5 and a list of the wrong answers. Each wrong answer gets one cause:
  - the golden set;
  - the extraction (phase 2-3);
  - a tool limit;
  - the agent's choice;
  - retrieval;
  - the judge.
- [x] **Review:** read the failures with the user. Decide which causes are fixed in Task 7 and which only get written down. Run 1: plain RAG 19 + 4 of 40, GraphRAG 17 + 9 of 40 (single + cross). GraphRAG's 14 wrong answers: 10 from the extraction, 3 from the agent trusting an empty date, 1 from two documents sharing a title. The causes are in `docs/evaluation/phase-6-run1-causes.json`, checked against the graph (46 CUAD clauses missing from it: 23 never extracted, 23 dropped by the phase 3 clause check). The user chose fixes A, B and C for Task 7; the clause sweep (D) is documented, its cost to be weighed after run 2.
- [x] **Step 3: Commit** `docs: phase 6 first results`

### Task 6: Tune `k` in search_chunks

Spec 9.1 says `k` is tuned during evaluation, in a range of 3 to 10.

**Cut (decided with the user after run 2).** Fixes A and B were chosen by reading run 1's failures, so the 40 golden questions now work as a dev set. Tuning `k` on them would be one more adjustment to the same questions, and the score would say less about contracts the system has not seen. The system is frozen for the rest of this phase; `k` keeps its default. Tuning it belongs with a held-out test set (new CUAD contracts, measured once), which the user weighs after this phase together with the clause sweep (D).

### Task 7: Fixes chosen from the failures

Decided at Task 5's Review (a deviation from the plan: B and C change the phase 3 extraction):
- **A. An empty field sends the agent to the text** (tool output, no new LLM call).
- **B. Parties of the preamble:** a party named in a contract's opening but missing from its graph is extracted again.
- **C. A recalibrated clause check:** neighbouring passages as context; a clause is dropped only on a clear "no". Measured first with the phase 3 extraction report against CUAD.
- **D (not now):** a clause sweep, one question per contract and category; documented in the results with its cost.
- The exclusivity limit and the 3 weak evidence edges of phase 5 stay documented.

Rules for each fix:
- a test first;
- prefer the tool or the data over the prompt;
- one commit per fix.

- [x] **Step 1:** the fixes, one per commit. Measured with the phase 3 extraction report against CUAD (30 contracts):
  - **A** (`0c3cd91`): `get_contract_details` returns a hint naming the missing fields. Tested on Neo4j; its effect shows in run 2.
  - **B** (`f0d4c25`): the cause was not the LLM but our own check. The header LLM had the three parties; `add_parties` dropped them as "name not in its quote" (markdown `**` inside the name, or a party defined by reference and named in a table below). Markdown stars are now removed before the value check, and a name written anywhere in the preamble is accepted. The three contracts were extracted again (110 calls, 306k input + 12k output tokens, about US$ 0.15-0.30, above the US$ 0.10-0.15 estimate). Party recall 90.5% -> 95.2%. The other 27 contracts keep their old extraction; the code change applies to later extractions.
  - Re-extraction is not deterministic: the three contracts came back with slightly different clauses, and clause recall fell 74.7% -> 72.0% (136 -> 131), precision 77.7% -> 78.0%. Part of any run 1 -> run 2 difference is this noise, not a fix.
  - **C, tried and reverted.** Of the 75 clauses the check rejected, 52 are right (CUAD lacks them) and 23 wrong. Reading the 23: about 9 were the check being too strict or seeing too little text; about 14 were a quote on another topic (a table of contents line, a "change order" filed as Change Of Control) while CUAD's clause is elsewhere in the contract, never extracted. So "drop only on a clear no" would bring the wrong quotes back as evidence; C was redesigned as neighbouring passages, two CUAD readings taken from the category questions (an exclusive license is Exclusivity; named affiliates are third party beneficiaries) and re-asking only the rejections (82 calls, 170k + 4k tokens). Result: clause recall 74.7% -> 75.3%, precision 77.7% -> 75.7%. Not worth it: reverted (code, prompt and verdicts), the old check run on the new clauses (12 calls). The remaining wrong drops come from the extraction quoting the wrong place, which is what D targets.
  - Overfitting risk, written down: the check's rules and the golden set both come from CUAD on the same 30 contracts. A held-out measure (about 10 new CUAD contracts, about US$ 1-2) is the real cure; the user decides after run 2.
- [x] **Step 2 (paid, about US$ 1.36):** a second full run, then the subagent scoring. Its numbers go next to the first run's in the results table, never in their place. Run 2 cost US$ 0.38: plain RAG 23 of 40, GraphRAG 31 of 40.
- [x] **Review:** the before and after table, read with the user (`docs/evaluation/phase-6-results.md`). The user then froze the system for the rest of the phase.

### Task 8: Pending from phase 4

- [x] Regenerate `docs/evaluation/phase-4-tools.md` on the current graph, which has had edge texts since phase 5. 9 calls, no shape problems. `filter_contracts` now carries its quotes (largest call 865 -> 2,387 characters) and `get_contract_details` its hint. The largest result, 6,460 characters, is far below Deep Agents' offload limit (about 80,000), so the hidden `read_file` gap is not reached today.

### Task 9: Before the PR

- [x] The reviewer subagent got only the branch and the goal. It regenerated the golden set (identical), rescored every saved run (identical) and checked run 2 question by question (GraphRAG +5, none worse). 8 findings, none critical; the user chose to fix 1, 2, 4, 5, 6 and 7, each with a test, and no saved score changed:
  1. OpenAI 429 and 5xx errors escaped `run_question` and crashed the script after the paid run: now a failed answer (`a47fc00`).
  2. The golden law named next to another law or "not found" scored correct: now goes to the judges (`845523f`).
  3. Task 9 not done: README, figure, spec 8.3 (this task).
  4. "None of its 5 contracts" read as a count of 5: now goes to the judges (`69c2ac8`).
  5. Vertical Enterprises never matched by its short names (`56dae66`).
  6. The judges' output had no `run_id` and the batch split and merge lived outside the repo: `--judge-batches` and `--merge-verdicts`, checked to reproduce run 2 (`a90a14e`).
  7. A party kept through the preamble left no trace that its quote does not name it: `weak_quotes` in the build report (`265e530`).
  8. Left for later, written in the PR: `upload_dataset` matches examples by id only, so an edited golden answer would not reach LangSmith (low risk while the set is frozen).
- [x] The full test suite, paid integration tests included (the user approved about US$ 0.15): 361 unit tests and 41 integration tests passed.
- [x] The README: the phase 6 status, and "How phase 6 works" with one figure (`docs/evaluation-pipeline.svg`, from its `.json`, on a real run 2 question). Phase 6 marked done in `docs/phases.svg`. Spec 8.3 gets the measured result.
- [ ] The PR text in English. The user merges.

## Notes for later (not in this phase)

- **Large tool results and the hidden `read_file`.** Deep Agents' `FilesystemMiddleware` cannot be removed (the docs call it required scaffolding). It still offloads any tool result over 20,000 tokens (about 80,000 characters) to its virtual filesystem and leaves the LLM a 10-line preview with "use read_file". Our harness profile hides `read_file` (`BUILT_IN_TOOLS` in `agent/agent.py`), so such a result could not be read back. Our tools return a few passages at a time, far below the limit, but the largest real result was not measured. Options: show only `read_file` and `grep`, or a test that no tool result can pass the limit. Found by reading `deepagents` 0.7.46 (`graph.py`, `middleware/filesystem.py`) and https://docs.langchain.com/oss/python/deepagents/context-engineering#offloading.
- **MCP and a second source (idea for a later phase).** Connect an MCP server, for example SharePoint, next to the Neo4j graph, so one agent answers over both. Deep Agents connects MCP servers; this project uses none yet.
