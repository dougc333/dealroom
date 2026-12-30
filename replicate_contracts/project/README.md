<p align="center">
  <img src="docs/brand/logo.svg" width="128" height="128" alt="contract-graphrag logo: a contract page whose lines connect to graph nodes">
</p>

<h1 align="center">contract-graphrag</h1>

<p align="center">
  <b>Ask questions across 30 commercial contracts and get answers that quote the contract text.</b><br>
  On questions that span several contracts, a knowledge graph built from them answers 9 of 20 where plain RAG answers 4.
</p>

<p align="center">
  <a href="https://github.com/matuck40/contract-graphrag/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/matuck40/contract-graphrag/ci.yml?branch=main&style=flat-square&label=CI"></a>
  <a href=".python-version"><img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-3776ab?style=flat-square&logo=python&logoColor=white"></a>
  <a href="https://fastapi.tiangolo.com"><img alt="FastAPI" src="https://img.shields.io/badge/API-FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white"></a>
  <a href="https://github.com/astral-sh/ruff"><img alt="Ruff" src="https://img.shields.io/badge/lint-Ruff-261230?style=flat-square&logo=ruff"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/github/license/matuck40/contract-graphrag?style=flat-square"></a>
</p>

<p align="center">
  <a href="#results">Results</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#get-started">Get started</a> ·
  <a href="#development">Development</a> ·
  <a href="#status-and-limits">Status and limits</a>
</p>

<p align="center">
  <img src="docs/ui-screenshot-top.png" alt="The web page: a question about Excite's anti-assignment clauses, its answer, and the contract quotes behind it" width="100%">
</p>

| Cross-document questions | Cost of the 40 questions | Every quote checked | Delivery |
|---|---|---|---|
| **9 of 20** answered, against 4 of 20 for plain RAG (12 against 5 after two fixes) | **US$ 0.09**, against US$ 0.33 for plain RAG | a quote not copied word for word from a tool result is dropped; 83% of the kept ones support their claim | CI on every push, 449 offline tests, API image 495 MB, runs on local Kubernetes |

## Results

Forty questions with exact answers, computed from CUAD's human annotations,
go to two agents that differ only in their tools: plain RAG searches the
contract text; GraphRAG can also filter and walk a graph of the parties,
laws and clauses extracted from it. Same model (`gpt-5.4-mini`), same limits,
same source check.

| Run | System | Single-passage | Cross-document | All | Sources supported | Cost |
|---|---|---|---|---|---|---|
| 1 | Plain RAG | 19 of 20 | 4 of 20 | 23 of 40 | 75% | US$ 0.33 |
| 1 | GraphRAG | 17 of 20 | 9 of 20 | 26 of 40 | 83% | US$ 0.09 |
| 2 | Plain RAG | 18 of 20 | 5 of 20 | 23 of 40 | 69% | US$ 0.29 |
| 2 | GraphRAG | 19 of 20 | 12 of 20 | **31 of 40** | 84% | US$ 0.09 |

Run 1 is the honest score, taken before any change; run 2 follows two fixes
chosen on the same questions, so they now work as a dev set. Plain RAG's code
did not change between runs: its swing is the run-to-run noise of an LLM
agent. Every answer, its score and the cause of each wrong one are in
[the results report](docs/evaluation/phase-6-results.md). To run it again
(paid: the costs above, and a LangSmith key for the experiments):

```bash
uv run --env-file .env python scripts/evaluate.py --system graphrag
uv run --env-file .env python scripts/evaluate.py --system rag
```

## How it works

![Architecture: ingestion, query and quality](docs/architecture.svg)

Plain RAG retrieves the chunks most similar to the question, which works when
the answer sits in one passage and fails when it has to be counted, compared
or connected across contracts. Here, ingestion runs once: each PDF is cut into
chunks and indexed in OpenArch for hybrid search, and an LLM extracts the
parties, governing laws and 33 kinds of clauses into Neo4j, each fact tied to
the chunk that proves it. At question time a Deep Agents agent combines four
tools, chunk search and three fixed graph queries, and the API keeps only the
quotes it can find word for word in what the tools returned. Conversations are
saved in Postgres, every step is traced in LangSmith, and the API logs one
JSON line per event.

The design is in [docs/spec.md](docs/spec.md); how each part was built, phase
by phase, with a figure for each, is in
[docs/how-it-works.md](docs/how-it-works.md).

## Get started

Requirements: [uv](https://docs.astral.sh/uv/), Docker, and an OpenAI API
key. Building the graph costs about US$ 2.25 of OpenAI calls for the
extraction, plus a little for the clause check and the embeddings; a question
then costs a fraction of a cent (US$ 0.09 for the 40 of the evaluation).

```bash
git clone https://github.com/matuck40/contract-graphrag && cd contract-graphrag
make install                                                   # dependencies and dev tools
cp .env.example .env                                           # then fill in the OpenAI key and the passwords
docker compose -f infra/docker-compose.yml --env-file .env up -d   # OpenArch, Neo4j, Postgres
# Download CUAD_v1.zip from https://www.atticusprojectai.org/cuad and unzip it into data/raw/
uv run python -m contract_graphrag.ingestion.ingest                # 30 contracts -> chunks in OpenArch
uv run python scripts/preview_chunks.py --all --save               # the chunks the extraction reads
uv run python -m contract_graphrag.ingestion.extraction.extract    # LLM: facts per contract
uv run python -m contract_graphrag.ingestion.extraction.clause_check   # LLM: each clause checked
uv run python -m contract_graphrag.ingestion.graph.load            # facts -> Neo4j
uv run uvicorn contract_graphrag.main:app --env-file .env          # open http://localhost:8000/
```

Every step, what it prints and what it costs, the API by `curl`, the local
Kubernetes cluster (`scripts/kind-up.sh`) and the pages that show the data:
[docs/running.md](docs/running.md).

## Development

```bash
make install      # uv sync: the dependencies and the dev tools (pytest, Ruff, ty)
make format       # rewrite the layout and sort the imports
make check        # what CI runs: Ruff lint, format check, ty, offline tests
make              # list every target
```

[Ruff](https://docs.astral.sh/ruff/) lints and formats (line length 120,
security rules on); [ty](https://docs.astral.sh/ty/) checks the type hints of
`src/`, `scripts/` and `tests/`. Every rule turned off, file or line, says why next to
it, in `pyproject.toml` or in a `# noqa` comment.

## Tests

```bash
make test               # unit tests: no network, no key, about ten seconds
make test-integration   # needs Docker running, .env and the CUAD data; paid API calls
```

The unit tests use fake OpenAI and OpenArch clients. The integration tests
run the real pipeline on a few contracts, check that a rerun changes nothing,
and that a search filtered by one contract never returns another's chunks.
The ingestion ones cost a fraction of a cent, since embeddings come from the
cache; the extraction one makes 31 LLM calls (about US$ 0.075) and fails if
any fact of the Vitamin Shoppe ground truth is missing.

One unit test is a safety net for the extraction rules: it rebuilds the
ground truth from the facts a perfect LLM would return, on the real chunks,
and fails if any rule drops a true fact. Two more keep the docs honest: the
Python examples of the README and `docs/` are type-checked, and every
relative link and image in them must exist.

## Repository layout

```
src/contract_graphrag/        one folder per domain; shared pieces at the top
  main.py          FastAPI app: opens the clients, mounts the routers
  config.py        settings read from .env
  clients.py       connections opened once at start-up, closed at shutdown
  database.py      conversation memory on Postgres (LangGraph checkpointer)
  dependencies.py  what every route can ask for (FastAPI Depends)
  exceptions.py    shared errors: a service down (503), the rest (500)
  http_client.py   the one HTTP client, shared by OpenArch and OpenAI
  logs.py          JSON log lines, the request id middleware
  vector_store.py  the VectorStore interface the search depends on
  embeddings.py    embedding vectors from the OpenAI API
  chat/            POST /ask: router, service, schemas
    agent/         the agent, its prompt, the source check
    tools/         the four agent tools, argument checks, chunk search
  conversations/   GET /conversations/{thread_id}: repository, service, router
  health/          GET /health: one check per service
  ui/              GET /: the web page (one HTML file) that asks through /ask
  graph_model/     graph schema, name normalization, quote check
  neo4j_db/        Neo4j client with a time limit on every query
  openarch/        OpenArch REST client and its VectorStore
  ingestion/       the load path, never imported by the API
    subset, parse, clean, chunking, parquet, ingest, pipeline
    extraction/    prompt, llm, facts, build, clause_check, compare, extract
    graph/         amendments, evidence, Neo4j load
  evaluation/      golden set, scoring, extraction evaluation
scripts/           chunk preview and viewer, evaluation, kind-up.sh, the phases figure
tests/             unit/ mirrors the source folders; integration/;
                   fixtures/ (the hand-written ground truth); shared fakes
infra/             docker-compose.yml, kind-config.yaml
k8s/               Kubernetes manifests: services, API, ingestion Job
Dockerfile         two images: the API (the default) and the ingestion Job
.github/           CI: tests and image build on every push
docs/              spec, how-it-works, running, results, plans, figures
```

## Status and limits

All 15 phases of [the plan](docs/spec.md#9-development-phases) are done.
What it does not do, or not yet:

- **The scores come from a dev set.** The fixes of run 2 were chosen on the
  same 40 questions; an honest next measure needs questions on contracts the
  system has never seen.
- **The extraction is the main source of error.** Seven of GraphRAG's nine
  wrong answers in run 2 are clauses the graph lacks or has in excess.
- **A checked quote is a real quote, not proof of the claim.** The source
  check proves the text exists in the contract; whether it supports the
  answer was judged by Claude subagents (83% in run 1, 84% in run 2), not by
  people.
- **Sources name the contract by its id,** not its title, on the page and in
  the API.
- **Local only.** One API replica on a local kind cluster; the images are not
  pushed to a registry, and a conversation's busy lock (409) lives in one
  process.
- **30 contracts, English, from CUAD.** No upload: ingestion is a script and a
  Kubernetes Job, not an endpoint.

## Data, credits and license

The contracts come from the Contract Understanding Atticus Dataset,
[CUAD v1](https://www.atticusprojectai.org/cuad), by The Atticus Project,
licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
CUAD itself is not redistributed here (download it as shown in
[Get started](#get-started)); two pieces of it are: the 33 clause category
definitions in `src/contract_graphrag/ingestion/extraction/prompt.py` and the
contract quotes in `tests/fixtures/`. They stay under CC BY 4.0. The
contracts are public SEC filings.

The code is released under the [MIT License](LICENSE).
