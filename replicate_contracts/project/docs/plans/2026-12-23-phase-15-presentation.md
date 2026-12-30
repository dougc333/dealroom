# Phase 15: Presentation — Implementation Plan

> Tasks are done one at a time, in order. Each ends with a **Review** step. Claude writes all code and tests (dev-com-lucca plugin: `modo-dev` + `professor` + `readme`). The user asked on 2026-12-23 for the remaining phases to run without stopping: decisions below were taken by Claude, with the alternatives written down; commits, push, PR and merge go ahead once `make check` and CI pass.

**Goal:** the README becomes the repository's front page: what it is, that it works, the numbers, how to run it. The story of how it was built moves to `docs/`.

**Why:** the repository is public and goes on a CV. Today the README opens with a 15-row phase table and fourteen "How phase N works" sections before the first command; a visitor wants the product and the result first.

```
README.md (front page)                         docs/how-it-works.md (the build, phase by phase)
  logo · name · one sentence · badges            phase table + phases figure (15 phases)
  screenshot of the page (phase 14)              "How phase 1..14 works", moved as they are
  highlights: measured facts                     design notes
  Results: the phase 6 table + command         docs/running.md (every step in detail)
  How it works: architecture + one paragraph     the 11 steps, kind, reproducing, looking
  Get started: the commands, the cost first      at the results
  Development · Status and limits · Data, license
```

## Global Constraints

- **Done when:** the README follows the order of the `readme` skill; every number in it comes from a file of the repository; the code examples type-check (a test); `make install` and `make check` pass in a fresh clone; on GitHub, in a branch, the badges load and the images and links work, in the light and the dark theme; `make check` passes locally and in CI.
- **No paid call. Cost: US$ 0.** English only. No visibility change.

## Decisions (taken without stopping; alternatives kept here)

- **D1. The name stays `contract-graphrag`.** It says what it is; renaming the repository breaks the links already on a CV and a profile. *Alternative:* three new names for the user to choose from: left to the user, as a separate decision.
- **D2. A simple logo of our own,** `docs/brand/logo.svg`: a contract page whose lines connect to graph nodes, on a dark rounded square, so one file reads on GitHub's light and dark themes. *Alternative:* two files with `<picture>`: more to keep in step for no gain at 128 px.
- **D3. The phase story moves to `docs/how-it-works.md`, unchanged;** the detailed run steps to `docs/running.md`. The README keeps the shortest path and links to both. *Alternative:* keep everything in the README: 800 lines before the license.
- **D4. Badges:** CI, Python 3.12, FastAPI, Ruff, license; `flat-square`. No coverage badge: CI does not measure it.
- **D5. A test type-checks the Python examples of the Markdown docs.** The README's search example has been wrong since phase 11 (`oa=` instead of `store=`), and no test saw it. The test extracts each `python` block and runs ty on it.
- **D6. The phases figure** (still 8 phases) is redrawn for 15 from `docs/phases.json` by `scripts/draw_phases.py`, so it can be edited again.

## Tasks

### Task 1: Code examples that type-check

- [x] Test first: every `python` block of `README.md` and `docs/*.md` passes `ty check`; it fails on the search example.
- [x] Fix the example: `store=OpenArchVectorStore(...)`, the OpenAI client from `embeddings_client`, both on `open_http_client()`. Type-checked only: running it makes one embedding call (paid, a fraction of a cent).
- [x] **Review:** `make check`; a mutation (`kk=5`) turned the test red.

### Task 2: The phases figure

- [x] `docs/phases.json`, `scripts/draw_phases.py`, `docs/phases.svg` with 15 phases (same style as the old one).
- [x] **Review:** rendered and checked.

### Task 3: The story moves to `docs/`

- [x] `docs/how-it-works.md`: the phase table, the figure, "How phase N works" 1 to 14, the design notes; image paths fixed for the new folder.
- [x] `docs/running.md`: the 11 steps, kind, reproducing the numbers, looking at the results.
- [x] **Review:** every image and link of both files resolves: a test now checks every relative link and image of `README.md` and `docs/*.md`; moving the sections without fixing the paths turned it red (the figures of `how-it-works.md`), the fixed move turned it green.

### Task 4: The front page

- [x] `docs/brand/logo.svg`, checked on a white and a dark page, at 128 and 32 px. While at it, `docs/architecture.svg` and its `.drawio` source lost their stale texts ("Target design... Phases 1-4 are built", "client app", "pytest + Docker image").
- [x] README in the skill's order: top, screenshot, highlights, Results, How it works, Get started, Development, Status and limits, Data and license.
- [x] **Review:** every number traced to its file (results: `docs/evaluation/phase-6-results.md`; 495 MB: phase 13; 447 tests: `pytest`; US$ 2.25: `docs/running.md`). `scripts/evaluate.py` says about US$ 0.017 a question, which does not match the measured US$ 0.09 for 40: the README quotes only the measured table. Links checked by the test. In a fresh clone of the branch: `make install`, then `make check`: 442 passed, 5 skipped (they need the CUAD data, which is not in the repository; the same in CI).

### Task 5: On GitHub

- [x] Push the branch; open its README on GitHub in the light and the dark theme (headless Chrome, `--color-scheme`): the logo, the five badges, the screenshot and the architecture load in both; the five section links have their anchors; `docs/how-it-works.md` (16 images) and `docs/running.md` (3) have none broken; the spec link reaches section 9. Two fixes came out of it: the screenshot, 1500 px tall, pushed the results far down, so the README shows its top 640 px (`docs/ui-screenshot-top.png`; the full one stays in `docs/how-it-works.md`); and the repository's About text still said "In progress: phases 1-2 of 8 done", now replaced by the cross-document result (`gh repo edit --description`; after review finding 1, run 1's).
- [x] **Review:** screenshots read.

### Task 6: Before the PR

- [x] `dev-com-lucca:revisor`: 2 important and 3 minor findings, all fixed:
  1. **Important.** The headline, the first highlight and the GitHub About text quoted run 2 (12 of 20 against 5), which the same README calls a dev set; run 1 is the honest score. They now lead with run 1 (9 of 20 against 4), and give run 2 as "after two fixes"; the cost and sources highlights moved to run 1 too (US$ 0.09 against 0.33; 83%).
  2. **Important.** The architecture still drew two arrows the code does not have: Evaluation calls the agent in process (`scripts/evaluate.py` imports `ask`), not the API by REST; the extraction reads the chunks saved as JSON, not OpenArch, and the Neo4j load fetches the OpenArch ids. Arrows and labels fixed in the SVG and the `.drawio` source.
  3. `docs/running.md` said a question costs about one cent; the README and the measure (US$ 0.09 for 40) say a fraction of a cent. Fixed.
  4. The link test ignored `href=` and `#anchors`. It now reads both and checks an anchor against the target's headings, slugged as GitHub does, outside code blocks; tested on a fake page, and a broken README shortcut (`#get-startd`) turned it red.
  5. The CI badge was GitHub's own style, and two badges had no link: the CI badge now comes from shields.io in `flat-square`, Python links to `.python-version`, FastAPI to its site.
- [ ] PR, CI, merge.
