# MCTS plan for Project Ridgeline

**Task:** `corporate-ma/review-data-room-red-flag-review` (13 files, 50 criteria)
**Code:** `dealroom_harness/pipelines/mcts_explorer.py`
**Baseline:** 27/50 (`run-20261222-204039`), 1,128 seconds
**Status:** plan only; none of the changes below are made yet

## Goal

Raise MCTS from 27/50 to at least 38/50 without breaking any criterion that passes today. For comparison, runs without the confirmatory agent scored 32 (flat exhaustive, `run-20261222-205950`) and 30 (Beam Search, `run-20261222-195145`).

Ridgeline is small enough to read in full, so flat exhaustive is the natural choice for this room. The value of fixing MCTS here is that Ridgeline is quick to test. The payoff would be in large rooms, where reading everything is not practical.

## How MCTS works here

MCTS (Monte Carlo Tree Search) spends a fixed number of investigations, called rollouts, and lets early results decide where to look next.

1. **Select.** Start at the deal and walk down the tree. Untested branches go first. After that, pick the branch with the best mix of good past results and few visits (the UCB1 score).
2. **Expand.** Split the deal into topics, and ask the model for up to three theories per topic.
3. **Test.** Investigate one theory with up to two searches or file reads, then conclude.
4. **Update.** Score the result and pass the score back up, so good topics get visited more.

| Setting | Default | Meaning |
|---|---|---|
| `rollouts` | 24 | Total investigations. Set with `DEALROOM_MCTS_ROLLOUTS`. The baseline run completed 16. |
| `exploration_c` | 1.414 | Higher tries neglected topics more; lower sticks with what is working |
| `branch_factor` | 3 | Theories per topic |
| `max_depth` | 3 | Deal, topic, theory, follow-up |
| `hop_budget` | 2 | Searches or reads per investigation |

A result scores 1.0 if confirmed, plus up to 0.8 for dollar size, 0.25 for a verified quote and 0.20 for two or more source files. A cleared item scores 0.35, an unproven one -0.20 and a duplicate -0.25.

## What went wrong

| Problem | Evidence |
|---|---|
| **It keeps finding one issue** | 11 of 14 findings are about change of control. The search phrase used for every topic ends in "change of control". |
| **Files are missed** | No finding cites the CIM, employee benefits summary, org chart or Phase II ESA. |
| **Rewards favor repeats** | Several findings use the $38.7M loan balance as their exposure, so each earned nearly the full dollar bonus. |
| **It never digs deeper** | No follow-up was created. The 16 rollouts all went to first-level theories, and 5 theories were never tested. |
| **It runs one call at a time** | The rollouts run in a plain loop and ignore `DEALROOM_CONCURRENCY`. |

## The plan

"Targets" are the criteria each step should turn from FAIL to PASS. "Ceiling" is the score if every target so far passes.

| Step | Change | Targets | Check before scoring | Ceiling |
|---|---|---|---|---|
| 0 | Add a way to run without cached replies, then run the baseline twice | none | Two scores, giving the normal run-to-run spread | 27 |
| 1 | Take the memo's author from the buyer's counsel in the LOI | C-045 | "From" line says Thornfield, not Greylock | 28 |
| 2 | Add a standard facts table: debt, add-backs, customers, holdback, lawsuits | C-046, 048, 049, 050 | Every row has a value and a source file | 32 |
| 3 | Give each topic its own neutral search phrase, and guarantee every file is opened at least once | C-001, 002, 004, 012, 016, 019, 023 | All 13 files opened; no single theme exceeds a third of findings | 39 |
| 4 | Reserve about a third of rollouts for follow-ups that compare a finding with a second file | C-006, 013, 018, 021 | At least 5 follow-ups tested, each citing two files | 43 |
| 5 | Require four parts per finding: evidence, age or reliability, consequence, deal protection | C-003, 005, 014, 020, 022, 024, 031 | No finding has an empty part | 50 |

Two supporting changes:

- **With step 3, fix the reward.** Count each dollar amount once, and do not treat a loan's principal as exposure. Detect duplicates by source and amount as well as title.
- **After step 5, add parallel rollouts.** Test a small batch at once, marking each chosen branch as busy so the batch spreads out. Check that the vLLM log shows more than one running request and that the score stays within the normal spread.

50 is a ceiling, not a forecast.

## How to verify

Run after each step, one step at a time:

```bash
DEALROOM_STRATEGY=mcts python3 -m dealroom_harness.eval.runner \
  --task corporate-ma/review-data-room-red-flag-review --no-agent
```

Then inspect `runs/<run_id>/corporate-ma__review-data-room-red-flag-review/`: `record.json` has the score, and `deliverables/mcts_tree.json` has the tree.

A step is accepted when:

1. Its check passes.
2. Most of its target criteria pass in two runs with fresh replies.
3. The 27 criteria that pass today still pass, including all 4 distractors.
4. The gain is larger than the spread measured in step 0.

**Keep it honest:** never put rubric answers in prompts or search phrases. Try the finished version on `diligence/media-recap`, so the changes are not tuned to one room.

## When to stop

If MCTS is still below flat exhaustive (32) after step 4, keep it for large rooms only and stop tuning it on Ridgeline.
