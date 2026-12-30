# Plan: fix a context assembly error (worked example, C-027)

**Goal:** turn one failed check into a pass, and prove each step before moving to the next.

**The error type:** a context assembly error means the search found the right passages, but no single beam had all the facts in front of it.

> For grading and design only. The solver must never see this file or the check's wording.

## The failing check

| | |
|---|---|
| **Check** | C-027: the $38.7M bank loan must be repaid within 5 business days of a sale ($12.4M revolver + $26.3M term loan) |
| **Run** | `run-20261222-195145`, `beam_search`, 30 of 50 |
| **Verdict** | FAIL: "The memo does not identify the High Plains credit agreement's change-of-control provision…" |
| **Label** | ASSEMBLY |

| Fact | Beams that saw it |
|---|---|
| Repay within 5 business days | `d0_b22`, `d1_b31` |
| $38.7M owed | `d0_b24`, `d1_b32` |

## Why the facts never met

**Both facts are in the same paragraph.** It is line 78 of `credit-agreement-summary.docx`. The search found that paragraph for beam `d0_b22`, then cut it off mid-sentence.

What the beam was given ends like this:

> …total outstanding Obligations under the Credit Agreement include $12,400,000 u

What the file goes on to say:

> …$12,400,000 under the revolving facility and $26,300,000 under the term loan, for an aggregate funded principal balance of $38,700,000…

Search results are limited to 150 tokens. This paragraph is 194.

## Choosing the fix

| Option | Fixes C-027's context? | Why, or why not |
|---|---|---|
| Let beams make more lookups | Maybe | The beam doesn't know its text was cut, so it has no reason to look again |
| **Return the whole paragraph** | **Yes** | Small change, and it helps every strategy |
| Read whole sections (`beam_cover`) | Yes | Already written. It also gives the loan section its own beam, which matters in step 4. |

Do both of the last two. They fix different things.

## The code change

**Applied** in `dealroom_harness/pipelines/room_index.py`:

```python
MAX_PARAGRAPH_TOKENS = 400


def _grounded_snippet(chunk, q_terms, max_tokens=150):
    ...
    # NEW: a paragraph a little over budget is returned whole. Cutting it can drop
    # the sentence that completes the fact.
    if max_tokens < count_tokens(lines[best_idx]) <= MAX_PARAGRAPH_TOKENS:
        return chunk.start_line + best_idx, lines[best_idx]

    # If the single best line still exceeds budget, window directly within it.
    if count_tokens(lines[best_idx]) > max_tokens:
        ...
```

131 of Ridgeline's 1,852 lines are longer than 150 tokens, and none is longer than 400. So nothing in this data room would be cut mid-paragraph any more.

### Measured: the same recorded searches, before and after

| | Before | After |
|---|---:|---:|
| C-027 | ASSEMBLY | **All facts in `d0_b22` and `d1_b31`** |
| C-016 (penalty not reserved) | RETRIEVAL | **All facts in one beam** |
| Checks with every fact in one beam, of 36 | 21 | **23** |
| Average search result | 134 tokens | 158 tokens |
| Longest search result | 150 tokens | about 320 tokens |

The cost is about 18% more search text.

## Steps

Do them in order. Stop at the first one that doesn't match "Expect".

### 1. Confirm the failure (no GPU)

```
python3 tools/beamsearch_check.py runs/run-20261222-195145 | grep C-027
```

**Expect:** `ASSEMBLY`, with each fact held by different beams.

### 2. Write a test that fails (done)

In `tests/test_pipelines.py`:

```python
def test_long_paragraph_is_not_cut(self) -> None:
    hits = search_room(self.index, "employment agreements summary severance change of control", k=8)
    para = next(h for h in hits if h["doc_id"] == "credit-agreement-summary.docx" and h["start_line"] == 78)
    self.assertIn("five (5) business days", para["snippet"])
    self.assertIn("$38,700,000", para["snippet"])
```

It failed on `$38,700,000` before the change.

### 3. Make the change and run the tests (done)

```
python3 -m unittest discover -s tests
```

All 152 tests pass. One old test, `test_search_room_key_ridgeline_identifiers`, insisted on 150 tokens or fewer. Its limit is now 400, because that rule is what caused the error.

Then check that full coverage still holds:

```
python3 tools/beamsearch_check.py --cover | grep "C-027\|Facts"
```

**Expect:** C-027 is `READY` in `s8` and `p9`.

### 4. Check that the model reports it (GPU, 1 call)

**A complete context isn't enough.** Beam `d0_b22` was asked about severance. Even with the whole paragraph, it may report only severance, and C-027 would become a MODEL error. So use the beam whose job is to report every problem in the loan section:

```
python3 - <<'PY'
from dealroom_harness.data import load_vdr_corpus
from dealroom_harness.llm import LM
from dealroom_harness.pipelines.beamsearch_cover import COVER_PROMPT, _Reader, split_sections

FILE, WORDS = "credit-agreement-summary.docx", "Mandatory Prepayment upon"
docs, _ = load_vdr_corpus("dealroom_data/harvey-labs/tasks/corporate-ma/review-data-room-red-flag-review/documents")
by_id = {d.doc_id: d for d in docs}
part = next(s for s in split_sections(by_id[FILE]) if WORDS in s.text)
findings, look_up, error, _ = _Reader(by_id, LM(tag="demo/one-beam"), "").ask(
    COVER_PROMPT, f"PART: {part.label}\n\n{part.shown()}", {FILE}, part.label)
print("PART:", part.label, "| ERROR:", error or "none")
for f in findings:
    print("-", f.title, "|", f.summary)
print("LOOK UP:", look_up)
PY
```

**Expect:** a finding with the 5 business days, $38.7M, $12.4M and $26.3M.

### 5. Run it and grade it (GPU, about 81 beam calls)

```
DEALROOM_STRATEGY=beam_cover python3 -m dealroom_harness.eval.runner --task corporate-ma/review-data-room-red-flag-review
python3 tools/beamsearch_check.py runs/<new run id> | grep C-027
```

**Expect:** `C-027 PASS`, without the "passed anyway" note.

The same run also covers step 6 of `retrieval.md`, so one run tests both plans.

## If it still fails

| Label in the new run | What it means | Go to |
|---|---|---|
| RETRIEVAL | The loan section was not read. Look at `coverage.unread` in `beam_trace.json`. | Step 3 |
| ASSEMBLY | The paragraph was split or cut again | Step 3 |
| LOST | The beam's call failed | Run again |
| MODEL | A beam had everything and didn't report it. Look at `ledger` in `beam_trace.json` to see if the finding was merged or left out. | Step 4 |

## The other kind of assembly error

C-027 is the simple kind: one paragraph, cut short. **C-031** (asbestos claims) is the harder kind: its facts really are in different sections, and different beams held them. Whole paragraphs don't fix it. `beam_cover` does, by giving linked sections to one beam. After C-027 passes, repeat steps 1, 4 and 5 for C-031.

## What the saved runs already show

C-027 passed in **5 of 6** full Ridgeline runs (flat, flat with the agent, and MCTS). Only the Beam run failed. The MCTS memo quotes the exact sentence that Beam's search cut off. So the LLM reports the repayment when it gets the full text. Beam has not been run again since the fix.

## Done when

- [ ] C-027 passes in **two** runs. One pass could be luck.
- [ ] C-016 and C-031 are checked too.
- [ ] The four distractor checks, C-032 to C-035, still pass.
- [ ] All tests pass, including the new one.
