# Plan: fix a retrieval error (worked example, C-019)

**Goal:** turn one failed check into a pass, and prove each step before moving to the next.

**The error type:** a retrieval error means no beam was ever shown a passage it needed. No model or prompt can fix that.

> For grading and design only. The solver must never see this file or the check's wording.

## The failing check

| | |
|---|---|
| **Check** | C-019: identifies the union (NLRB) election petition, and that the sales brochure left it out |
| **Run** | `run-20261222-195145`, `beam_search`, 30 of 50 |
| **Verdict** | FAIL: "The memo does not identify the NLRB election petition…" |
| **Label** | RETRIEVAL |

It needs two passages from two files:

| Passage | Where |
|---|---|
| "The Company received notice of an NLRB election petition filed November 4, 2024, relating to 62 field technicians…" | `employee-benefits-summary.docx`, line 72, a footnote |
| "The Company's workforce is entirely non-unionized…" | `confidential-information-memorandum.docx`, lines 56 and 158 |

## Why it was never found

1. **The search packed in too many topics.** The code did look for unions, inside this search: `retention pool severance change of control union NLRB ERISA`. "Severance" and "change of control" fill many files, so the footnote came **8th**.
2. **The code keeps only 6 results, then starts leads from the first 2 files.** Being 8th means being dropped.
3. **Beams came close and still missed it.** 6 of the 14 beams were shown another part of the benefits file. None was shown the footnote.

The search engine isn't at fault: searching for just `NLRB` puts the footnote 1st.

## Choosing the fix

| Option | Finds this footnote? | Why, or why not |
|---|---|---|
| Keep more results | No | It would be fetched, but leads still start from only the first 2 files |
| Add an `NLRB` search | Yes | Only works for problems we already know about. That is fitting to the answer key. |
| **Give every section its own beam** | **Yes** | Needs no search words, so it works for problems nobody predicted |

## The code change

Round 1 stops searching and reads everything. **This part is already written**, in `dealroom_harness/pipelines/beamsearch_cover.py`.

Before, in `beam_explorer.py`:

```python
hits = self.search_fn(q_terms, k=6)      # fixed search words, best 6 results
for h in hits:                           # start leads from the first 2 files
    ...
    added_for_angle += 1
    if added_for_angle >= 2:
        break
```

After, in `beamsearch_cover.py`:

```python
everything = [s for d in docs_by_id.values() for s in split_sections(d, cfg.section_chars)]
sections, skipped = _spread(everything, cfg.max_sections)   # anything skipped is reported
round1 = run_all(sections, read)                            # one beam per section
```

## Steps

Do them in order. Stop at the first one that doesn't match "Expect".

### 1. Make the test strict enough (done)

The evidence list asked only for the petition. The check also needs the brochure's claim, so it was added. Otherwise we could mark this fixed too early.

The list is in `evidence/corporate-ma__review-data-room-red-flag-review.json`. C-019 now needs both `nlrb` and `brochure_union`.

### 2. Confirm the failure (no GPU)

```
python3 tools/beamsearch_check.py runs/run-20261222-195145 | grep C-019
```

**Expect:** `RETRIEVAL`, with both passages never retrieved.

### 3. Confirm the fix retrieves both (no GPU)

```
python3 tools/beamsearch_check.py --cover | grep "C-019\|Facts"
```

**Expect:** both passages retrieved, 37 of 37 facts. C-019 changes from `RETRIEVAL` to **`ASSEMBLY`**: different beams hold the two halves. The retrieval error is fixed, and a second gap is now visible.

### 4. Check that the model reports the petition (GPU, 1 call)

Run just the one beam that reads the footnote:

```
python3 - <<'PY'
from dealroom_harness.data import load_vdr_corpus
from dealroom_harness.llm import LM
from dealroom_harness.pipelines.beamsearch_cover import COVER_PROMPT, _Reader, split_sections

FILE, WORDS = "employee-benefits-summary.docx", "NLRB election"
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

**Expect:** a finding about the petition with "62 field technicians" and "November 4, 2024", and a look-up about the workforce or unions.

### 5. Check that the two halves meet (no GPU)

Round 2 searches for each look-up phrase and adds the best new result. That is how the brochure's claim reaches the beam holding the petition. It depends on the model's wording:

| Look-up phrase | Brings in the brochure's claim? |
|---|---|
| non-unionized workforce | Yes |
| workforce unionization | Yes |
| union status of employees | No |
| labor relations | No |
| management statements about employee relations | No |

**If step 4 gave a phrase like the last three,** change `connect()` in `beamsearch_cover.py` to add the best result from each of the first 3 new files, not just one. Then test all five phrases again before going on. This change is not written or measured yet.

### 6. Run it and grade it (GPU, about 81 beam calls)

```
DEALROOM_STRATEGY=beam_cover python3 -m dealroom_harness.eval.runner --task corporate-ma/review-data-room-red-flag-review
python3 tools/beamsearch_check.py runs/<new run id> | grep C-019
```

**Expect:** `C-019 PASS`, without the "passed anyway" note.

## If it still fails

| Label in the new run | What it means | Go to |
|---|---|---|
| RETRIEVAL | The section was not read. Look at `coverage.unread` in `beam_trace.json`. | Step 3 |
| ASSEMBLY | The petition and the brochure's claim never met | Step 5 |
| LOST | The beam's call failed | Run again |
| MODEL | A beam had both and didn't report it. Look at `ledger` in `beam_trace.json` to see if the finding was merged or left out. | The prompt, or the 40-finding limit |

## What the saved runs already show

- **The LLM notices the petition when it reads the footnote.** It listed it in the triage step of `run-20261222-060523-be0f` (flat strategy).
- **A later step dropped it,** so it never reached that memo. C-019 failed in all 6 full runs. Watch `ledger` in `beam_trace.json` for the same thing.
- No saved run shows the LLM pointing out that the brochure left it out.

## Done when

- [ ] C-019 passes in **two** runs. One pass could be luck.
- [ ] C-020 (what a union would mean) is checked too; it needs the same footnote.
- [ ] The four distractor checks, C-032 to C-035, still pass. More reading can mean more false alarms.
- [ ] No Ridgeline word, such as "NLRB", was added to the solver to get there.
