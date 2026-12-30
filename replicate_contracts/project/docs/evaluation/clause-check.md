# Phase 3: why the extracted clauses are checked twice

The first evaluation against CUAD ([phase-3-extraction.md](phase-3-extraction.md)) found clause
precision of 64%: of 250 clauses extracted, 91 were categories CUAD does not list for that contract.
This note explains what those extras were, the second LLM pass added to remove them, and what it
costs in recall.

## 1. The audit: extraction error or CUAD gap?

An extra is either an extraction error or a clause CUAD's annotators did not mark. The scores cannot
tell which, so a sample was judged blind.

- **Sample:** 30 extras from the six categories with the most of them, plus 7 controls (clauses both
  the extraction and CUAD have), shuffled.
- **Judges:** three independent LLM agents (Claude). Each saw only the category, its CUAD question,
  the quote and its chunk, never the label or the contract.
- **Calibration:** the judges accepted all 7 controls.

| Category | Extraction error (judges: no) | CUAD gap (judges: yes) | Unclear |
|---|---|---|---|
| Termination For Convenience | 5 of 5 | 0 | 0 |
| Third Party Beneficiary | 5 of 5 | 0 | 0 |
| Exclusivity | 4 | 1 | 0 |
| Non-Disparagement | 3 | 2 | 0 |
| Price Restrictions | 1 | 2 | 2 |
| Post-Termination Services | 1 | 4 | 0 |
| **Total (30)** | **19** | **9** | **2** |

About two in three extras were extraction errors, and they share a pattern: a clause on the right topic
but not the category. Examples include termination for breach, insolvency or force majeure filed as
Termination For Convenience, and "Nothing in this Agreement is intended to confer benefits ... other
than the parties" filed as Third Party Beneficiary, which says the opposite. The other third are real
clauses CUAD does not mark, mostly payment obligations that survive termination. Every item, verdict and
reason is in [clause-audit.json](clause-audit.json). To audit a new extraction, see
`uv run python -m contract_graphrag.evaluation.clause_audit --help`.

## 2. The check

`uv run python -m contract_graphrag.ingestion.extraction.clause_check` runs after the extraction. For each
extracted clause it makes one small LLM call:

- **In:** the category, its CUAD question, the quote and the chunk it came from.
- **Out:** a one-sentence reason, then `fits` (true or false).

A clause that does not fit is dropped with its `HAS_CLAUSE`, `BINDS` and `BENEFITS` edges. The
extraction's graphs stay in `data/interim/facts/`. The checked graphs go to
`data/interim/facts_checked/`, which the load and the evaluation read. Each verdict is saved in
`data/interim/clause_checks/` and reused while the quote and the check prompt are unchanged.

The check is much cheaper than extracting again: one category and one passage in, one sentence out. A
full run on the 30 contracts was 250 calls, about 290k input and 13k output tokens with `gpt-5.4-mini`.
Extracting again would also repeat the parties, dates and governing law, which were already right.

## 3. Two versions of the check

| Clauses | Matched | Extra | Missed | Precision | Recall | F1 |
|---|---|---|---|---|---|---|
| As extracted (no check) | 159 | 91 | 23 | 64% | 87% | 0.74 |
| Check, first prompt | 121 | 33 | 61 | 79% | 66% | 0.72 |
| **Check, current prompt** | **136** | **39** | **46** | **78%** | **75%** | **0.76** |

The first prompt read the CUAD questions literally and said "when in doubt, answer false". It dropped
true clauses: all 8 Uncapped Liability clauses, because an indemnity "for any and all damages" does not
literally say "uncapped", and Cap On Liability clauses that exclude consequential damages without a
maximum amount. CUAD's annotators file both under those categories. The current prompt:

- states how CUAD reads Cap On Liability, Uncapped Liability and Anti-Assignment;
- drops "when in doubt, answer false";
- judges the whole passage when the quote is only a heading.

Then 5 of the 8 Uncapped Liability clauses were kept.

## 4. What is left

- **The check removes about 52 wrong clauses for 23 true ones lost.** For the agent of phase 4, which
  cites clauses from the graph, a clause that is not there is a smaller harm than one cited wrongly.
- **The check errs too.** In the Cardlytics maintenance agreement it dropped "the Parties do not intend
  the benefits of this Agreement to inure to any third party", reading it as a disclaimer. The sentence
  makes an exception for "the Affiliates of Bank of America", which CUAD and the audit's judge counted
  as Third Party Beneficiary.
- **One quote per category per contract.** A category whose stored quote is weak can be dropped even
  when the contract has the clause elsewhere.
- **Price Restrictions still has 7 extras.** Some are CUAD gaps, judging by the audit.
- **The rules were tuned on the same 30 contracts they are measured on.** Expect a smaller gain on
  new contracts.
- **LLM answers vary a little between runs, even at temperature 0.** A re-run should land near these
  numbers, not on them.
