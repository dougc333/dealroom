# Phase 13: Lean Image — Implementation Plan

> Tasks are done one at a time, in order. Each ends with a **Review** step. Claude writes all code and tests (dev-com-lucca plugin: `modo-dev` + `professor`). The user asked on 2026-12-23 for the remaining phases to run without stopping: decisions below were taken by Claude, with the alternatives written down; commits, push, PR and merge go ahead once `make check` and CI pass.

**Goal:** An API image without the ingestion dependencies, smaller than phase 7's; the ingestion Job gets its own image; CI builds both.

**Why:** the API image carries what only ingestion uses. Measured in the phase 12 image (758 MB in phase 7): of 418 MB of Python packages, `pyarrow` takes 155 MB and `liteparse` 32 MB, and no API module imports either (`uv tree --invert`: both come from our own `pyproject.toml` only). A smaller image pulls and starts faster on a new node, and has less code that could hold a vulnerability.

```
pyproject.toml:  pyarrow, liteparse ──► dependency group "ingestion" (installed by default on a laptop)
Dockerfile:      target ingestion ──► uv sync --group ingestion ──► contract-graphrag-ingestion
                 target api (last, the default) ──► without it ──► contract-graphrag
```

## Global Constraints

- **Done when:** `docker build .` gives an API image smaller than phase 7's (758 MB), with no `pyarrow` or `liteparse` in it, that answers `/health` on Docker Compose; `docker build --target ingestion .` gives the Job's image; CI builds both and fails if the API image holds either package; `make check` passes locally and in CI.
- **No behavior change.** `uv sync` / `uv run` on a laptop still install everything, so every test and script runs as before.
- **No paid call. Cost: US$ 0.** English only.

## Decisions (taken without stopping; alternatives kept here)

- **D1. A dependency group, not an optional extra.** `[dependency-groups] ingestion = [...]` with `[tool.uv] default-groups = ["dev", "ingestion"]`: `uv sync` and `uv run` keep installing it, and only the Docker build leaves it out. *Alternative:* `[project.optional-dependencies]`: the standard for a library, but `uv run` would uninstall an extra not asked for, so every `make` target would need `--extra ingestion`.
- **D2. One Dockerfile, two targets.** The API is the last stage, so a plain `docker build .` still gives it; `--target ingestion` gives the Job's. *Alternative:* two Dockerfiles, with the build stage written twice.
- **D3. The ingestion image is named `contract-graphrag-ingestion`.** `k8s/ingest-job.yaml` and `scripts/kind-up.sh` use it.

## Tasks

### Task 1: The ingestion group

- [x] Test first: a fresh interpreter with `pyarrow` and `liteparse` blocked imports `contract_graphrag.main` (the API needs neither). The test reads the package list from the group itself, so it failed first (no group yet) and keeps guarding the list; a mutation (`import pyarrow` in `main.py`) turned it red.
- [x] `pyproject.toml`: `pyarrow` and `liteparse` move to the `ingestion` group; `default-groups` keeps it on a laptop; `uv.lock` updated.
- [x] **Review:** `make check` 440 passed; `uv sync` still installs both.

### Task 2: Two image targets

- [x] `Dockerfile`: a shared build stage for the dependencies of both; `ingestion` adds the group; `api`, last, does not.
- [x] CI: builds both targets; checks the API image holds neither package. The list is read from `pyproject.toml` on the runner; the step, run locally from the YAML, passed on the API image and failed on the ingestion image.
- [x] `k8s/ingest-job.yaml`, `scripts/kind-up.sh`: the ingestion image. Checked with `bash -n`; the kind cluster was not brought up again in this phase (no cluster running, and the Job's code did not change).
- [x] **Review:** API image 495 MB (phase 12: 760 MB; `.venv` 231 MB instead of 418 MB); ingestion image 760 MB. No `pyarrow`, `liteparse`, `pytest` or `ruff` in the API image; on Compose `/health` 200 with every service ok, `/conversations/never-asked` 404; the ingestion image imports the pipeline. Asked for: the API image on Compose answers `/health`; the ingestion image imports `contract_graphrag.ingestion.pipeline`.

### Task 3: Docs

- [x] README: status table, "How phase 13 works" with the sizes and a figure; the build commands.
- [x] **Review:** the README read; the figure rendered and checked.

### Task 4: Before the PR

- [x] `dev-com-lucca:revisor`: nothing important; the "done when" met (it rebuilt both images and ran the API on Compose). Three minor findings, all fixed:
  1. The CI check used `find_spec`, which takes an import name: a package whose import name differs from its distribution name (a dash, `pymupdf` as `fitz`) would pass unseen. Reproduced with `pydantic-settings`, reported absent from the API image though installed. Now it uses `importlib.metadata.distribution`; the step, run from the YAML, gives the right answer for `pydantic-settings` and for the group, on both images.
  2. The ingestion stage installed its group after `COPY src`, so every code change installed `pyarrow` and `liteparse` again (about 6 s). It now has its own dependency layer; after a code change only our package is rebuilt (0.5 s). Image sizes unchanged.
  3. The phase 7 README bullet was titled "One image, two commands" with the phase 13 change under it; the title now says "two images since phase 13".
- [ ] PR, CI, merge.
