# Beam Search plan for Project Ridgeline

**Task:** `corporate-ma/review-data-room-red-flag-review` (13 files, 50 criteria)
**Code:** `dealroom_harness/pipelines/beam_explorer.py`
**Baseline:** 30/50 (`run-20261222-195145`), 616 seconds, including about 5 minutes waiting on 2 timed-out calls. 3 of 14 investigations were lost to errors. The one recovered since repeats an existing finding, so it would not have raised the score; the effect of the other two is unknown.
**Status:** plan only; none of the changes below are made yet

## Goal

Raise Beam Search from 30/50 to at least 40/50 without breaking any criterion that passes today. For comparison, runs without the confirmatory agent scored 32 (flat exhaustive, `run-20261222-205950`) and 27 (MCTS, `run-20261222-204039`).

Beam Search is the better of the two searches to improve first. It scores higher than MCTS, takes about half the time and already runs in parallel.

## How Beam Search works here

Beam Search follows several leads at once, keeps the most promising and drops the rest.

1. **Seed.** Search each topic to build a list of possible leads.
2. **Prune.** Keep the best few. A lead loses points if its topic has already been picked, so the set stays varied.
3. **Investigate.** Check all kept leads in parallel, with up to two searches or file reads each.
4. **Score and go deeper.** Turn each confirmed lead into a follow-up question, prune again and repeat.

| Setting | Default | Meaning |
|---|---|---|
| `beam_width` | 10 | Leads kept per round (`DEALROOM_BEAM_WIDTH`). The baseline run started with 8. |
| `max_depth` | 3 | Maximum rounds (`DEALROOM_BEAM_DEPTH`) |
| `branch_factor` | 1 | Follow-ups per confirmed lead (`DEALROOM_BEAM_BRANCH`) |
| `hop_budget` | 2 | Searches or reads per investigation |
| `diversity_penalty` | 0.25 | Points lost for repeating a topic |

A result scores 1.0 if confirmed, plus up to 0.8 for dollar size, 0.25 for a verified quote and 0.20 for two or more source files. A cleared item scores 0.35, an unproven one -0.20 and a duplicate -0.25.

## What went wrong

| Problem | Evidence |
|---|---|
| **The second round added nothing, partly because of errors** | Of 6 follow-ups, 3 were duplicates and 3 were lost to errors: 2 calls hit the 300-second timeout, and 1 reply was discarded because an unescaped quote made its JSON invalid. All 6 findings came from round one. |
| **Follow-ups are generic** | With one follow-up per lead, every question uses the same template: check agreements, reserves and indemnity caps. |
| **Starting leads overlap** | With current settings, the 10 starting leads point to only 6 of the 13 files, and 3 point to the litigation summary. |
| **Files are missed** | No finding cites the employee benefits summary, which holds the union petition and 401(k) issues, or the Phase II ESA. |
| **Too few findings** | 6 findings cannot cover the 13 issues in the rubric, and nothing was cleared. |

## The plan

"Targets" are the criteria each step should turn from FAIL to PASS. "Ceiling" is the score if every target so far passes.

| Step | Change | Targets | Check before scoring | Ceiling |
|---|---|---|---|---|
| 0 | Retry timed-out calls and invalid JSON, add a way to run without cached replies, then run the baseline twice | none | No finding is lost to an error; two scores give the normal run-to-run spread | 30 |
| 1 | Take the memo's author from the buyer's counsel in the LOI | C-045 | "From" line says Thornfield, not Greylock | 31 |
| 2 | Add a standard facts table: debt, prepayment terms, customers, holdback, lawsuits | C-027, 028, 046, 047, 049, 050 | Shows $12.4M + $26.3M = $38.7M and the $263K premium | 37 |
| 3 | Start with at least one lead per file, and penalize repeating a file as well as a topic | C-010, 011, 015, 016, 019, 023 | Starting leads cover all 13 files | 43 |
| 4 | Replace the template with follow-ups that compare the finding with a named second file | C-013, 021 | At least half of follow-ups give a new confirmed or cleared result | 45 |
| 5 | Require four parts per finding: evidence, age or reliability, consequence, deal protection | C-020, 022, 024, 031 | No finding has an empty part | 49 |
| 6 | Record harmless items that were checked, and list them in the memo | C-041 | The cleared-items section is not empty | 50 |

Step 3 needs a `beam_width` of at least 13 for the first round. Later rounds can stay at 8 to 10.

50 is a ceiling, not a forecast. Steps 2 and 3 offer the most, with 12 criteria between them.

## How to verify

Run after each step, one step at a time:

```bash
DEALROOM_STRATEGY=beam_search python3 -m dealroom_harness.eval.runner \
  --task corporate-ma/review-data-room-red-flag-review --no-agent
```

Then inspect `runs/<run_id>/corporate-ma__review-data-room-red-flag-review/`: `record.json` has the score, and `deliverables/beam_trace.json` has every lead and its score.

A step is accepted when:

1. Its check passes.
2. Most of its target criteria pass in two runs with fresh replies.
3. The 30 criteria that pass today still pass, including all 4 distractors.
4. The gain is larger than the spread measured in step 0.

**Keep it honest:** never put rubric answers in prompts or seed searches. Try the finished version on `diligence/media-recap`, so the changes are not tuned to one room.

## Applying this to large rooms

One lead per file will not scale to 2,600 files. There, cover every subfolder instead, and give more leads to folders with many workbooks. In `media-recap`, run `run-20261222-102929-b965` started only 1 of its 16 leads in `4.0 Financial Reporting and Accounting`, where most of the missed answers were.

## When to stop

If a second round still adds no new findings after step 4, set `max_depth` to 1 and spend the saved calls on more starting leads.

## The three stages

Named after the assignment1-harness pipelines (`email_qa`, `daily_digest`). Each has a module in `dealroom_harness/pipelines/` and a `run_...` function in `adapters.py`.

| Stage | What it does | Saved in the run's `deliverables/` | Switch off with |
|---|---|---|---|
| `beamsearch_qa` | Each beam answers its question. It gets its passage and search results before its first model call. | `beam_trace.json` | `DEALROOM_BEAMSEARCH_SEARCH_FIRST=0` (search-first only) |
| `beamsearch_digest` | One model call reads all findings together and suggests merges, double counts and contradictions. Python applies only those that check out. | `beamsearch_digest.json` | `DEALROOM_BEAMSEARCH_DIGEST=0` |
| `beamsearch_review` | The agent settles open points and looks in files no finding used. Evidence it leaves out of an update is put back. | `beamsearch_review.json` | `--no-agent` |

If the digest or the review fails, the earlier findings are kept. Not yet measured on a real run.

## Finding out where a fact was lost

`tools/beamsearch_check.py` compares a run with `evidence/<task>.json`, which lists the passages each check needs. No GPU needed.

| Label | Meaning |
|---|---|
| RETRIEVAL | A needed passage never reached any beam |
| ASSEMBLY | Every passage was retrieved, but never all in one model call |
| LOST | A beam had everything, but a timeout or unusable reply ended it |
| MODEL | A beam had everything and finished, but the memo still failed the check |

The evidence file comes from the answer key, so it is for grading only. A test fails if solver code refers to it.

## Full coverage: `DEALROOM_STRATEGY=beam_cover`

Plain `beam_search` starts from fixed questions, so a passage no question points at is never read. `beam_cover` fixes that:

1. **Cover:** every section of every file is one beam. A section is split at its headings (or sheets), with small neighbours grouped up to about 3,000 tokens. If a reply fails, the section is read again in two halves.
2. **Connect:** Python pairs each section with the closest section of another file, by shared words. BM25 adds passages for what the round 1 beams asked to look up. The beam gets both sides in one call.
3. The digest and the review run as before.

`beam_trace.json` lists sections not read, links not examined, and what happened to every finding.

| Ridgeline, before any model call | `beam_search` | `beam_cover` |
|---|---:|---:|
| Checks with every fact in front of one beam | 14 of 36 | 30 of 36 |
| Checks with a fact never retrieved | 22 | 0 |
| Model calls | up to 42 | 81 |

These are upper limits, not scores. No real run yet. Limits: 150 sections (`DEALROOM_BEAM_MAX_SECTIONS`) and 80 links (`DEALROOM_BEAM_MAX_LINKS`), so it suits small rooms. In a room of thousands of files most sections would go unread, and the run says so.

Check it with `python3 tools/beamsearch_check.py --cover`.
