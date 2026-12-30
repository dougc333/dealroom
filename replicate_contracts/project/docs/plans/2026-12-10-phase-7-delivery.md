# Phase 7: Delivery — Implementation Plan

> Tasks are done one at a time, in order. Each ends with a **Review** step that is checked before the next task starts. Steps use checkboxes (`- [ ]`) to track progress. Claude writes all code and tests; each piece is explained before moving on (dev-com-lucca plugin: `modo-dev` + `professor`).

**Goal:** Run the same system on a local Kubernetes cluster. One image built from this repository serves the API and runs the ingestion. Plain YAML in `k8s/` brings up OpenArch, Neo4j, Postgres and the API on a fresh kind cluster. A Job loads the 30 contracts, and `POST /ask` answers through a port-forward. GitHub Actions runs the tests and builds the image on every push.

**Architecture:**
- A multi-stage `Dockerfile` installs the locked dependencies with `uv`. The image runs as a non-root user. Its default command is the API (`uvicorn`); the ingestion Job runs the same image with another command.
- A new `contract_graphrag.pipeline` command does the whole load in one run. It waits for the services to answer, ingests the 30 contracts into OpenArch, then loads the saved graphs into Neo4j. It does not run the LLM extraction: it reads the saved graphs in `data/interim/facts_checked/`. The embeddings come from the cache, so a normal run calls neither OpenAI model.
- `k8s/` holds one file per service: Postgres and Neo4j as StatefulSets with volumes; MongoDB (plus its replica-set init Job), OpenSearch and OpenArch, as in `infra/docker-compose.yml`; the API as a Deployment with a Service and `/health` probes; the ingestion as a Job. Settings come from a ConfigMap. Keys and passwords come from a Secret created from `.env` by a command, never committed.
- `k8s/kind-config.yaml` mounts the local `data/` folder into the kind node, so the Job reads the CUAD PDFs, the saved graphs and the embedding cache from there.
- `.github/workflows/ci.yml` runs `uv run pytest` (the offline tests) and `docker build` on every push and pull request.

**Tech Stack:** Docker, kind, kubectl, GitHub Actions. `kubectl` is installed. **`kind` is not:** `brew install kind`, asked before Task 4. No new Python dependency is expected.

**Spec:** `docs/spec.md` (sections 7, 9 phase 7)

## Global Constraints

- **Done when** (spec 7.4 and 9): "`kubectl apply -f k8s/` on a fresh kind cluster brings up all services, the ingestion Job finishes with the 30 contracts loaded, and `POST /ask` answers through a port-forward", and CI is green.
- **No secret in the image or the repository.** `.dockerignore` keeps out `.env`, `data/`, `notes/` and `.venv/`. The Secret is created from `.env` on the user's machine.
- **The Compose setup keeps working** for development (spec 7.1). Kubernetes is added next to it, not instead of it.
- **Unit tests run offline.** Anything that needs Docker, kind or OpenAI is checked by hand in a Review step, or marked `integration`.
- **The repository is in English only.**

## Cost estimate

| Step | OpenAI cost |
|---|---|
| Ingestion Job, embeddings from the cache | ~US$ 0 (a contract whose chunks changed would be embedded again: a fraction of a cent) |
| Loading the graphs | none: no LLM extraction in the Job |
| `POST /ask` through the port-forward: 2 or 3 questions | ~US$ 0.05 |
| **Phase total** | **~US$ 0.05** |

## Review Focus

1. **A secret in the image.** Expected: after the build, a check lists the files in the image and finds no `.env`, `data/` or `notes/`.
2. **The Job starting before OpenArch or Neo4j is ready.** OpenArch takes about a minute to start. Expected: the pipeline waits for each service with a time limit and then fails clearly, instead of failing on the first contract.
3. **The API starting before Postgres is ready** (review finding 9 of phase 5). Kubernetes starts every pod at once. Expected: the API retries for a while, and `/health` says "not ready" until Postgres answers; it does not crash at import.
4. **A second run of the Job duplicating data.** Expected: it is safe to rerun, as `ingest` and `load` already are (updated in place, `MERGE`).
5. **A Job that does not reach 30 contracts.** Expected: the Job ends with an error unless 30 contracts are in OpenArch and in Neo4j. It does not "succeed" with 29.
6. **Kind needing more memory than Docker has.** OpenArch, OpenSearch, MongoDB, Neo4j and Postgres together need several GB. Expected: memory requests set on each pod, and the README says how much Docker needs.

## Decisions taken before Task 1 (confirmed by the user on 2026-12-10)

- **D1. The Job loads the saved graphs and does not extract again.** Extraction costs about US$ 2.25 and its answers vary a little between runs. The published numbers come from the saved graphs. A fresh extraction stays a documented local step.
- **D2. The data reaches the cluster through a kind mount** (`extraMounts` of `data/` into the node, then a `hostPath` volume in the Job). It is not built into the image: the data is not in Git, it would make the image hundreds of MB larger, and the image must not carry data.
- **D3. The image is not pushed to a registry.** `kind load docker-image` copies it into the cluster. CI only builds it. Publishing to GHCR can come later.
- **D4. One API replica.** The "conversation still answering" lock (409) lives in the process memory, so two replicas would not share it. The manifest says `replicas: 1` and explains why.
- **D5. OpenSearch Dashboards stays out of Kubernetes.** It is a tool for looking inside the index during development, not part of the system.
- **D6. Two items left from phase 5 enter this phase, because Kubernetes exposes them:** the API waiting for Postgres at startup (Review Focus 3), and a timeout on Neo4j queries, so a stuck query does not hold a request forever. **These stay for later:** the 3 weak edges from phase 2, the phase 4 report regeneration, and finding 8 of phase 6.

## Tasks

### Task 1: The image

- [x] Test first: none can run offline for a Dockerfile. The check is by hand, in the Review.
- [x] `.dockerignore`: `.env*` (but not `.env.example`), `data/`, `notes/`, `.venv/`, caches, `.git/`.
- [x] `Dockerfile`, multi-stage: a build stage runs `uv sync --frozen --no-dev` into `/app/.venv`; the final stage copies only the virtual environment and `src/`, runs as a non-root user, exposes 8000 and starts `uvicorn contract_graphrag.api.app:app`.
- [x] Confirm that LiteParse works inside the image (it may need system libraries), by parsing one PDF in the container.
- [x] **Review:** `docker build` passes; image size reported; the file list inside the image shows no `.env`, `data/` or `notes/`; the container started against the Compose services answers `GET /health` with 200.
- Result: image 758 MB; runs as user `app`; `/app` holds only `.venv`, and no `.env`, `data/`, `notes/` or embedding cache was found; LiteParse parsed the Vitamin Shoppe PDF in the container (59,548 characters); the container on the Compose network answered `/health` with 200 (all four services ok).

### Task 2: One load command (`contract_graphrag.pipeline`)

- [x] Test first (offline, fakes): the pipeline waits for each service and gives up after its time limit with a clear message; it runs ingest, then load, in that order; it ends with an error when fewer than 30 contracts were loaded.
- [x] `src/contract_graphrag/pipeline.py`: wait for OpenArch and Neo4j, run the ingestion for all contracts, run the graph load, count the contracts in OpenArch and in Neo4j, exit non-zero unless both are 30.
- [x] Run it locally against Compose: it ends with 30 and 30 and makes no OpenAI call (embedding cache).
- [x] **Review:** tests green; local run output pasted; a second run changes nothing (same counts).
- Result: 5 offline tests; local run against Compose in 38 s: `30 contracts, 618 chunks, 0 failed`, then `Contract 30, Party 31, Clause 168, ...`; a second run gave the same counts. The pipeline runs the two existing commands as subprocesses, so their output and exit codes are unchanged. The OpenArch count is covered by the load itself, which stops if any contract is missing in OpenArch.

### Task 3: The API in Kubernetes conditions

- [x] Test first: with Postgres down at startup, the app still starts; `/health` answers 503 and names Postgres; once Postgres answers, `/health` is 200 and `/ask` works.
- [x] Test first: a Neo4j query that runs past its timeout ends with a clear error instead of hanging.
- [x] The code changes for both.
- [x] **Review:** tests green; the earlier API tests still pass.
- Result: the checkpointer opens without waiting for Postgres and creates its tables on the first health check or question (`LazyPostgresSaver.ensure_tables`); `/health` waits at most 2 s for Postgres. The tools get a `TimedDriver`: each query carries `NEO4J_QUERY_TIMEOUT_S` (default 10), and a timed-out query is a 504. By hand: API started with Postgres stopped, `/health` 503 naming Postgres; Postgres started, `/health` 200 two seconds later. 373 offline tests and the 5 memory integration tests (scripted LLM, free) pass.
- Note for Task 4: liveness should not depend on Postgres, or a Postgres outage would restart the API for nothing. Readiness uses `/health`; liveness needs a check of the process only.

### Task 4: The manifests (`k8s/`)

- [x] Ask before installing `kind` (`brew install kind`).
- [x] `infra/kind-config.yaml` with the `data/` mount (kept in `infra/`, not in `k8s/`, so that `kubectl apply -f k8s/` does not try to apply it).
- [x] ConfigMap with the public settings; the Secret command (`kubectl create secret generic ... --from-env-file=.env`) kept out of `k8s/`; it goes in the README in Task 6.
- [x] Postgres and Neo4j StatefulSets with volumes and Services.
- [x] MongoDB, its replica-set init Job, OpenSearch and OpenArch, translated from `infra/docker-compose.yml`, with volumes.
- [x] API Deployment (1 replica, readiness on `/health`, liveness on the TCP port only, memory requests) and Service.
- [x] Ingestion Job (same image, `python -m contract_graphrag.pipeline`, the `data/` volume, `backoffLimit: 3`).
- [x] **Review (the "done when"):** a fresh `kind create cluster`, `kind load docker-image`, the Secret, `kubectl apply -f k8s/`; all pods ready; the Job completes with 30 and 30; `kubectl port-forward` and two `POST /ask` answered with sources (~US$ 0.05, said before running). Output pasted. The cluster is deleted afterwards.
- Result: on a fresh cluster, every pod was ready with 0 restarts and the Job completed on its first try in about 6 minutes: `30 contracts, 618 chunks, 0 failed`, then `Contract 30, Party 31, Clause 168, Jurisdiction 8, PARTY_TO 62, HAS_CLAUSE 168, BINDS 247, BENEFITS 225, GOVERNED_BY 24, AMENDS 2`. Through the port-forward, "Which contracts are governed by the laws of Delaware?" answered with 2 contracts and 2 quoted sources (HTTP 200), and the follow-up "How many of them are there?" on the same thread answered "2 contracts" (HTTP 200), so the Postgres memory works in the cluster.
- Deviations and findings:
  - Neo4j crashed at start with `Unrecognized setting ... PORT.7687.TCP.PORT`: Kubernetes adds service-link variables such as `NEO4J_PORT_7687_TCP_PORT`, and the Neo4j image reads every `NEO4J_*` variable as a setting. Fixed with `enableServiceLinks: false` on the Neo4j pod.
  - `kind load docker-image` fails for the public multi-platform images; the node pulls them from the internet instead. Only our image needs loading.
  - On the first, non-fresh cluster, deleting and recreating the Job let two Job pods overlap, and one failed with a 409 "concurrent update" from OpenArch; the retry passed. On the fresh cluster it did not happen.
  - The first `POST /ask` gave HTTP 500 because the OpenAI key had expired. The API reports an upstream auth error as 500; a 503 would be clearer (for the review).

### Task 4b: One command for the local cluster (`scripts/kind-up.sh`, added on 2026-12-10)

- [x] Added at the user's request: creating the Secret by hand is easy to forget after changing `.env`. A script creates the cluster if it does not exist, loads the image, recreates the Secret from `.env`, applies `k8s/` and restarts the API.
- [x] **Review:** run it on the existing cluster (it must be safe to rerun) and on a fresh one; all pods ready.
- Result: on the existing cluster it took 20 s: no new cluster, the Secret updated, only the API restarted. After `kind delete cluster` it rebuilt everything in 5 min 52 s: 8 pods ready with 0 restarts, `pipeline done: 30 contracts in OpenArch and Neo4j`. The Secret is written with `create --dry-run=client -o yaml | apply`, so it works whether the Secret exists or not.
- Added on 2026-12-11, at the user's request: `--reload`. A finished Job does not run again on `kubectl apply` (`job.batch/ingest unchanged`), so a change in the ingestion code needed a manual `kubectl delete job`. With `--reload` the script deletes the Job with `--cascade=foreground` (its pod goes first, so two ingestion pods never overlap, the cause of the 409 seen in Task 4). Checked on a fresh cluster: the rerun with `--reload` took 52 s, the Job got a new uid and a new completion time, and it ended with `pipeline done: 30 contracts in OpenArch and Neo4j`; a wrong argument prints the usage and exits 2.

### Task 5: CI (`.github/workflows/ci.yml`)

- [x] On push and pull request: check out, install `uv`, `uv sync --frozen`, `uv run pytest`, `docker build`.
- [x] **Review:** the workflow runs green on the branch push (the push is asked first).
- Result: simulated first in a clean clone with no `.env` and an empty environment: 368 passed, 5 skipped, 41 integration tests deselected, so CI needs no secret. On GitHub, run 48779737667 on commit 2432cc5 was green: `test` in 24 s, `image` in 40 s. GitHub warns that `actions/checkout@v4` and `astral-sh/setup-uv@v6` target Node.js 20, which is deprecated; they still run.

### Task 6: Docs and PR

- [x] README: phase 7 row in the status table, "How phase 7 works" with a figure (dev-com-lucca `diagramas` format), "Running it on kind" with the commands and the Docker memory needed.
- [x] Spec: any deviation written back (one API replica, liveness on the port only, MongoDB and OpenSearch as StatefulSets, `kind-up.sh`).
- [x] Tests green; `dev-com-lucca:revisor` on the branch; accepted findings fixed with a test each and written here.
- Review (2026-12-11): no critical or important finding; 5 minor ones, all accepted.
  1. The spec did not list the graph query timeout: added to the 504 row and to the configuration table.
  2. No test failed if the API handed the tools the plain driver: `tool_deps()` extracted from `real_services()` and tested; removing `TimedDriver` now fails it (ce209a4).
  3. A finished Job cannot be edited, so `kubectl apply` fails after a change to a Job manifest: the script comment and the README say to use `--reload`, or `kubectl delete job mongodb-init`.
  4. `kubectl wait --for=condition=complete` waited the full 15 minutes on a failed Job: `wait_for_ingest` stops at once on `Failed`. Checked with a fake `kubectl` (Failed: exit 1 in 0 s; Complete: exit 0) and the jsonpath filter on a local file.
  5. CI had run only on 2432cc5: the branch is pushed again before the PR.
  - Left for later (in the PR): an OpenAI authentication error reaches the client as 500; 503 would say that a dependency is down.
- [ ] PR text (English).
- [ ] **Review:** PR opened after the user's yes.
