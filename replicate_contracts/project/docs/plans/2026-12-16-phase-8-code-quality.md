# Phase 8: Code Quality — Implementation Plan

> Tasks are done one at a time, in order. Each ends with a **Review** step that is checked before the next task starts. Steps use checkboxes (`- [ ]`) to track progress. Claude writes all code and tests; each piece is explained before moving on (dev-com-lucca plugin: `modo-dev` + `professor`).

**Goal:** Add a linter, a formatter, a type checker and a security check, with one command that runs them all, so that every step of the coming restructure (phase 9) is checked by them. This is the first item of the code review received on 2026-12-10, done before any file moves so that the formatting churn does not mix with the restructure diffs.

**Architecture:**
- **Ruff** is the linter and the formatter. Its `S` rules (from flake8-bandit) are the security check.
- **ty** is the type checker. It reads the type hints already in the code.
- A **Makefile** holds the commands: `make format`, `make lint`, `make typecheck`, `make test`, `make check`.
- CI runs the same checks as `make check`, so a push that breaks one fails.
- No runtime code changes behavior. Every fix keeps the 374 offline tests green.

**Tech Stack:** Ruff 0.17.7 and ty 1.4.0, as `dev` dependencies (not in the Docker image). GNU Make, already on macOS and on the CI runner.

**Spec:** `docs/spec.md` (section 9: the phase list is updated in Task 7)

## Global Constraints

- **Done when:** `make check` (lint, format check, type check, offline tests) exits with 0 locally and in CI, and the 374 offline tests still pass.
- **No behavior change.** A fix that could change behavior (for example `zip(..., strict=True)`) is decided case by case and tested.
- **Every suppression has a reason.** A `# noqa` or `# ty: ignore` names the rule and says why on the same line.
- **Formatting has its own commit**, listed in `.git-blame-ignore-revs`, so `git blame` skips it.
- **The repository is in English only.**

## Cost estimate

No OpenAI call. **US$ 0.**

## Measured before the phase (2026-12-16, without installing anything)

| Check | Result |
|---|---|
| `ruff format`, line length 88 (default) | 90 of 114 files would change |
| `ruff format`, line length 120 | 72 of 114 files would change |
| `ruff check`, rules of D2, `assert` and fake passwords allowed in tests | about 120 findings, most small (long lines, `zip` without `strict`, import order) |
| Security rules (`S`) on `src/` and `scripts/` | 6: 3 `random` used for sampling (not cryptography), 1 query built from a string in `openarch.py` (already guarded: `doc_id` must parse as a UUID), 1 `assert` and 1 `git` call by name in scripts |
| `ty check` | 115 diagnostics: 17 in `src/`, 9 in `scripts/`, 89 in `tests/` (mostly fakes passed where a real type is declared) |

## Review Focus

1. **A fix that changes behavior.** Expected: none; where a rule asks for one (`zip(..., strict=True)`, `raise ... from`), the plan records the choice, and a test covers it if behavior could change.
2. **A suppression that hides a real bug.** Expected: each `noqa` / `ty: ignore` has a reason that a reviewer can check.
3. **A type error that is a real bug** (for example `extract.py:126`, `mkdir` on a `Path | None`). Expected: a test reproduces it before the fix.
4. **CI and local disagreeing.** Expected: CI calls the same `make` targets with the same tool versions (pinned in `uv.lock`).

## Decisions to confirm before Task 1

- **D1. Line length 120.** The code is already written to about 120 characters. The default 88 would rewrap far more lines for no gain.
- **D2. Rule set:** `E`, `F` (errors), `I` (import order), `B` (likely bugs), `UP` (modern syntax), `SIM` (simpler code), `S` (security), `RUF` (Ruff's own). In `tests/`, `S101` (`assert`) and `S106` (fake passwords) are allowed: that is what tests do.
- **D3. ty checks `src/` and `scripts/` now; `tests/` comes later.** Most of the 89 test diagnostics are fakes standing in for real clients. Phase 9 rewrites the tests to use FastAPI's `dependency_overrides`, and the test folders move then; `tests/` joins the type check at the end of phase 9.
- **D4. The four errors in `agent/tools.py` (`_as_tool`) are suppressed with a reason, not fixed.** Phase 9 replaces `_as_tool` with LangChain's `@tool`.
- **D5. The spec's phase list is updated.** The review of 2026-12-10 adds phases before the presentation: 8 code quality, 9 restructure by domain, 10 conversation history endpoint, 11 vector store abstraction and shared HTTP client, 12 structured logs, 13 API-only image and CI, 14 UI, 15 presentation (the old phase 8).

## Tasks

### Task 1: Ruff, configured

- [x] `uv add --dev ruff` (asked: done 2026-12-16). Installed ruff 0.17.7.
- [x] `[tool.ruff]` in `pyproject.toml`: line length 120, target Python 3.12, the rules of D2, the test exceptions.
- [x] Run `ruff check` and `ruff format --check`; write the counts here.
  - `ruff check`: 118 findings (61 E501, 9 B905, 7 RUF001, 6 RUF043, 6 S311, 5 I001, 4 RUF012, the rest 1-3 each).
  - `ruff format --check`: 72 files would be reformatted, 58 already formatted.
  - Offline tests: 374 passed.
- [ ] **Review:** the configuration, line by line; the counts.

### Task 2: Formatting, alone

- [x] `ruff format .`; nothing else in the commit (2e3faef: 72 files, 1364+/656-).
- [x] `uv run pytest`: 374 pass.
- [x] `.git-blame-ignore-revs` with the commit id (in its own commit, 98a36c0).
- [x] **Review:** a few files in the diff, to see what the formatter changes and what it never changes (names, logic).

Deferred to phase 9 (found during this task): moving `lifespan` out of `create_app` as is breaks the
start-up, because it reads `services` from the closure (`NameError`, Ruff F821). The 374 tests did not
catch it: none uses `with TestClient(...)`, so the lifespan never runs in them. In phase 9 it moves to
`main.py` with a test that runs the lifespan first, and it reads the given services from `app.state`.

### Task 3: Lint fixes

- [x] Safe automatic fixes (`ruff check --fix`): import order, unused import, small rewrites (83451f3). SIM905 turned off: it rewrote a short `split()` word list as 21 lines.
- [x] By hand, one commit per rule group: long lines (`E501`, 5736b49; the prompt and golden data keep theirs), `zip` (`B905`, 073f0da), the rest (`B904`, `RUF012`, `RUF043`, `UP047` and others, 04ff621).
- [x] Security findings: each one fixed, or suppressed with its reason (c6f52ce). The only fix: an `assert` in `ask_examples.py` became `SystemExit`. The odd Unicode characters (`RUF001`) are the ones the normalizers handle, kept with `noqa`.
- [x] `uv run pytest` green after each commit (374 passed).
- [x] **Review:** `ruff check` reports 0 (`All checks passed!`); each suppression read.

### Task 4: ty

- [x] `uv add --dev ty` (ty 1.4.0); `[tool.ty.src]` in `pyproject.toml` checks `src/` and `scripts/` (D3) (f27852d).
- [x] Fix the `src/` diagnostics; one that is a real bug gets a failing test first. None was a bug (a41ab6c).
- [x] Fix the `scripts/` diagnostics (a41ab6c).
- [x] **Review:** `ty check` reports 0. Real bugs: none. Missing hints: the Neo4j queries (`cast` to `LiteralString`, built only from constants), `RelationshipType` in `build.py`, `None` checks, `Generator` for `@contextmanager`, `itemgetter` in `graph_tools.py`. Ignored with a reason: the four in `_as_tool` (D4).

### Task 5: Makefile

- [x] Targets: `install` (`uv sync`), `format`, `lint`, `typecheck`, `test`, `test-integration` (prints that it calls paid APIs and needs Docker Compose), `check` (lint + format check + typecheck + test).
- [x] `make help` lists the targets (also the default: `make` alone).
- [x] **Review:** `make check` run, exit 0: Ruff and ty pass, 130 files formatted, 374 tests passed.

### Task 6: CI

- [x] `.github/workflows/ci.yml`: the `test` job runs `make check` instead of `uv run pytest` (the same sequence passed locally: `uv sync --frozen`, `make check` exit 0).
- [ ] **Review:** CI green on the pull request.

### Task 7: Documentation

- [x] README: a short "Development" section with the `make` commands; the status table gets the new phases. The Tests section uses `make test`, and says ten seconds, not "under a second".
- [x] `docs/spec.md` section 9: the phase list of D5, each with a "done when"; 9.3 now ends at `phase/15-presentation` and tags `v1.0` after phase 15.
- [x] **Review:** README and spec read; this plan updated with what changed during the phase.

Left for later: `docs/phases.svg` still draws eight phases; it is redrawn with the phase 15 presentation work.

## Review before the PR (2026-12-17)

A fresh review of the branch against `main` found nothing critical or important, and four minor findings:

1. The `strict=True` zip in `embeddings.py` changes behavior (a short API answer used to pair texts with the wrong vectors and write them to the cache) but had no test. Fixed: `test_a_short_answer_fails_before_the_cache_is_written` (7d7de72), red without `strict=True`, green with it.
2. The `ty: ignore` on `inspect.cleandoc(function.__doc__)` gave the wrong reason. Fixed: every tool has a docstring, which `test_tool_descriptions` checks (63b9eb7). A tool without one would still fail there; `_as_tool` goes away in phase 9.
3. Six suppressions had their reason on the line above, or none. Fixed: each names its reason on the same line (63b9eb7).
4. The README marks phase 8 done before CI ran on the branch. Kept: the PR is merged only with CI green (task 6 review).
