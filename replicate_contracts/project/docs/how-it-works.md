# How contract-graphrag works, phase by phase

The system was built in fifteen phases that follow the data, from the PDF
to an answer in the browser, then the engineering around it. Each section
below was written when its phase was merged; the [README](../README.md)
has the summary, the results and how to run it.

## Phases

| Phase | What it builds | Status |
|---|---|---|
| 1. Documents to chunks | PDF → chunks → embeddings → OpenArch, vector search | **Done** |
| 2. Chunks to facts | LLM extraction into a fixed schema, verbatim-quote check | **Done** |
| 3. Facts to graph | Clause check, normalization, Neo4j load, extraction evaluation | **Done** |
| 4. Graph to tools | Four agent tools: hybrid chunk search and fixed Cypher queries | **Done** |
| 5. Tools to answers | Agent with checked sources, conversation memory, `POST /ask`, traces | **Done** |
| 6. Answers to evidence | Golden set, plain RAG baseline, evaluation | **Done** |
| 7. Delivery | Docker image, CI, local Kubernetes | **Done** |
| 8. Code quality | Ruff (lint, format, security rules), ty, Makefile, CI runs `make check` | **Done** |
| 9. Restructure | Packages by domain (FastAPI layout), dependencies with `Depends` | **Done** |
| 10. Conversations | `GET /conversations/{thread_id}`: a conversation read back | **Done** |
| 11. Storage seams | Vector store interface, one shared HTTP client | **Done** |
| 12. Logs | Structured JSON logs with a request id and the thread id | **Done** |
| 13. Lean image | API-only Docker image, CI updated | **Done** |
| 14. UI | A small web page to ask questions | **Done** |
| 15. Presentation | Results table, final README | **Done** |

![Development phases](phases.svg)

## How phase 1 works

Our code does the parsing, chunking and embedding; OpenArch stores the
results and runs the vector search.

![Phase 1: the data between the ingestion steps](ingestion-pipeline.svg)

Ingesting the 30 contracts gives **618 chunks** in about 1 minute (about
2 seconds per contract). A full run costs under US$ 0.01 in OpenAI calls; a
second run makes no OpenAI call at all, because every chunk text is already
in the cache.

## How phase 2 works

An LLM reads every chunk and returns facts in a fixed shape; our code keeps
only the facts it can prove and merges them into one graph per contract.

![Phase 2: the data between the extraction steps](extraction-pipeline.svg)

- **Two passes.** Pass 1 reads the first chunk (the preamble) for the title,
  dates and parties with their aliases ("Client" is Vitamin Shoppe). Pass 2
  reads every chunk, given that party list, for clauses (the 33 CUAD
  categories, sent with CUAD's own definitions), the governing law and the
  term. Both use OpenAI structured output (`gpt-5.4-mini`, `temperature=0`):
  the answer must fit a Pydantic model.
- **Every fact carries a quote, and is kept only if the quote proves it.**
  The quote must be written in its own chunk, word for word, and the value
  must be named inside the quote, as whole words: a real sentence about Texas
  cannot prove `GOVERNED_BY California`. Dropped facts are listed with the
  reason, never lost in silence.
- **One graph per contract**, validated by the schema as it is built: 4 node
  labels, 6 relationship types, and only the 6 allowed triples. Every edge
  keeps the id of the chunk that proves it.

**Result on the test contract (Vitamin Shoppe).** Every fact of the
hand-written ground truth is found (4 clauses, 23 relationships) in each of
the three integration-test runs. The model also returns extra clauses;
judged one by one against CUAD's own definitions, several are real clauses
that CUAD's annotators marked "No", and the rest are wrong, a few per run
with the current prompt. Precision is measured over all 30 contracts in
phase 3. A run makes 31 LLM calls and costs about
US$ 0.075 per contract.

More diagrams: [the three checks](extraction-flow.svg) and
[what each fact becomes, on real data](build-example.svg).

## How phase 3 works

The 30 contract graphs become one graph in Neo4j, after a second LLM pass
reviews the clauses and the names are made to match across contracts.

![Phase 3: the data between the steps from facts to graph](load-pipeline.svg)

- **The LLM checks its own clauses.** The extraction, asked for 33
  categories at once, often filed a clause on a related topic: termination
  for breach as Termination For Convenience, or "nothing in this Agreement
  confers benefits on third parties" as Third Party Beneficiary. A second
  call per clause asks only whether the passage answers its category's CUAD
  question with yes, and drops it if not (250 clauses in, 175 kept).
  Why and how it was tuned: [docs/evaluation/clause-check.md](evaluation/clause-check.md).
- **One name per company and per law.** "Excite, Inc." and "EXCITE INC" are
  one party; "NY", "State of New York" and "the laws of New York" are one
  jurisdiction. Without it, "which contracts is Excite in?" would miss half.
- **Each contract takes its OpenArch id**, so the agent can go from a
  contract in the graph to its chunks in OpenArch. Every fact already
  carries the id of the chunk that proves it.
- **Amendments point to the agreement they amend** (`AMENDS`), taken from
  CUAD's file names, not from the LLM.
- **Loading twice changes nothing.** Uniqueness constraints and `MERGE`
  update a contract in place; nothing is written unless every contract is
  found in OpenArch.

**Result.** Neo4j holds 30 contracts, 31 parties, 175 clauses, 8
jurisdictions and 727 relationships. Without the clauses, the graph shows
who signs which contract and under which law: each law (blue) gathers its
contracts (light pink) and their parties (dark pink).

![Neo4j Browser: the 30 contracts with their parties and governing laws](images/neo4j-phase3-graph.png)

The query behind it, to paste in the Neo4j Browser (http://localhost:7474):

```cypher
MATCH party = (:Party)-[:PARTY_TO]->(c:Contract)
OPTIONAL MATCH law = (c)-[:GOVERNED_BY]->(:Jurisdiction)
OPTIONAL MATCH amends = (c)-[:AMENDS]->(:Contract)
RETURN party, law, amends
```

Against the CUAD annotations
([full report](evaluation/phase-3-extraction.md)):

| Field | Precision | Recall |
|---|---|---|
| Parties | 97% | 90% |
| Agreement date | 90% | 79% |
| Effective date | 100% | 91% |
| Expiration date | 100% | 25% |
| Governing law | 100% | 100% |
| Clauses | 78% | 75% |

Precision: of the facts extracted, the share CUAD also has. Recall: of the
facts CUAD has, the share extracted. Expiration recall is low by design:
CUAD computes dates such as "the second anniversary of the Effective Date",
and the graph keeps the sentence instead of guessing a date. One pair of
party names may be the same company (VerticalNet Enterprises LLC and
VerticalNet, Inc.), out of 31 parties.

## How phase 4 works

The agent of phase 5 will not write queries. It gets four tools, each a
plain Python function with a fixed query behind it, and picks one by its
description.

![Phase 4: the four tools, what each starts from and returns](tools.svg)

- **Search finds the passage; the graph finds what the passage does not
  say.** `search_chunks` returns the chunks closest to the question.
  `get_graph_context` takes their ids and returns the facts read from them
  (hop 1) and the facts one step further, read from chunks the search never
  returned (hop 2): the contract a clause belongs to, its parties, its law.
- **Hybrid search.** OpenArch fuses a vector search and a word search with
  Reciprocal Rank Fusion. With a contract filter and a small `k`, the vector
  side could miss chunks (the index filters after the nearest neighbours are
  found), so the tool asks for at least 20 candidates and keeps the top `k`.
- **Hop 2 stays near the question.** It follows only the edges that say
  where a fact sits (`PARTY_TO`, `GOVERNED_BY`, `AMENDS`, `HAS_CLAUSE`), and
  never steps from a law or through the clauses a party signed elsewhere:
  from New York or from Excite it would pull in every contract they touch.
  At most 40 statements are returned, and the answer says when it was cut.
- **Every answer can be cited.** Each statement ends with its chunk id;
  each contract `filter_contracts` lists carries the chunk ids that prove
  the match.
- **The LLM's arguments are checked before any query.** Party and law names
  are matched to the graph's spelling ("excite" is "Excite, Inc."); a wrong
  value comes back as a readable error that names the closest matches,
  never as a failed query.

![Why the graph complements RAG: hop 1 and hop 2 on the Vitamin Shoppe contract](graph-vs-rag.svg)

**Result.** The questions of the spec, each through its tool path, run on
the full graph ([report](evaluation/phase-4-tools.md)): 9 calls, every
answer in the expected shape, from 542 to 6,879 characters (about 140 to
1,700 tokens) of JSON for the LLM to read.

## How phase 5 works

A question goes to `POST /ask`. The agent reads it, picks one of the four
tools, reads the JSON it gets back, and repeats until it can answer. Every
quote in the answer is then checked against what the tools returned, before
the answer leaves the API.

![Phase 5: the steps from a question to an answer with checked sources, on a real run](agent-pipeline.svg)

- **Deep Agents builds the loop; we give it what runs inside.** The model
  (`gpt-5.4-mini`, `temperature=0`), the system prompt, the four phase 4
  functions as tools, and the answer's shape: `{answer, sources: [{chunk_id,
  quote}]}`, enforced by OpenAI's structured output. Deep Agents' own tools
  (files, to-do list, sub-agents) are switched off: the LLM sees only ours.
- **A source is kept only if it can be checked.** Its quote must be written,
  word for word, in a tool result of the conversation with the same
  `chunk_id`, and be at least three words long; our code then adds the
  contract's `doc_id`. In the first real runs the LLM invented quotes and
  changed words in real ones; both are dropped and logged, never shown.
- **Every fact comes with text to quote.** `filter_contracts` returns the
  matching clauses, and the sentence that names the party or the law: at
  load time each party and law edge of the graph keeps the sentence of its
  chunk that names it.
- **Memory per conversation.** LangGraph saves the conversation in Postgres
  after every step, keyed by `thread_id`; sending the same `thread_id` again
  continues it. A second question on a thread that is still answering gets
  `409`.
- **Limits and errors.** At most 12 graph steps and 60 seconds per question
  (`504`); a service down gives `503`, any other error `500` with no details.
  `GET /health` names the service that is down.
- **Traced.** With a LangSmith key in `.env`, every question appears in
  LangSmith with each LLM call, its exact messages and tools, and each tool
  call with its arguments and result.

More diagrams: [the agent graph and where each part is written](agent-graph.svg)
and [one conversation, step by step: what each checkpoint saves](agent-conversation.svg).

**Result.** The questions of spec 5.2 and the plan's checks, through the
running API ([report](evaluation/phase-5-answers.md)): every answer
cites the right contract, and the question about something the contracts do
not cover is answered "not found" with no source. Those questions were also
used to find and fix the agent's mistakes, so three held-out questions,
asked only after the fixes, are reported apart: two answered from the right
contracts; the third, which parties are bound by exclusivity across all
contracts, covers only one of the nine, because no tool call lists who is
bound without naming a party. Phase 6 measures the agent on a golden set.

## How phase 6 works

Forty questions with exact answers, built from CUAD's human annotations, go
to two systems: GraphRAG, the phase 5 agent with its four tools, and plain
RAG, the same agent with `search_chunks` only. Python scores what rules can
read; Claude subagents judge the rest and every cited source.

![Phase 6: the steps from the CUAD annotations to a score for each system, on a real question](evaluation-pipeline.svg)

| Run | System | Single-passage | Cross-document | All | Sources supported | Cost |
|---|---|---|---|---|---|---|
| 1 | Plain RAG | 19 of 20 | 4 of 20 | 23 of 40 | 75% | US$ 0.33 |
| 1 | GraphRAG | 17 of 20 | 9 of 20 | 26 of 40 | 83% | US$ 0.09 |
| 2 | Plain RAG | 18 of 20 | 5 of 20 | 23 of 40 | 69% | US$ 0.29 |
| 2 | GraphRAG | 19 of 20 | 12 of 20 | **31 of 40** | 84% | US$ 0.09 |

- **The golden set.** Twenty questions answered by one passage (a law, a
  date, a yes or no) and twenty that need several contracts (how many, which
  ones, which parties). Every answer is computed from CUAD's annotations, not
  written by hand, and the set is frozen in
  [golden-set.jsonl](evaluation/golden-set.jsonl).
- **Rules first, judges second.** Laws, dates, yes or no, counts and company
  lists are read by `evaluation/scoring.py`: free, and the same verdict every
  time. An answer the rules cannot read, and every cited source, goes to four
  Claude subagents that follow [the same instructions](evaluation/judge-instructions.md)
  and see both systems shuffled together.
- **Run 1 is frozen; run 2 comes after two fixes.** Every wrong answer of run
  1 got a cause. Two fixes followed: the tool says when a field is missing
  from the graph, so the agent reads the text instead of answering "not
  stated" (A), and our quote check no longer drops parties the LLM had found
  (B). A third, a looser clause check, was measured, did not pay off and was
  reverted (C). GraphRAG gained five answers and lost none; plain RAG, whose
  code did not change, gained five and lost five: that is the run-to-run
  noise of an LLM agent.
- **What is left is the extraction.** Seven of GraphRAG's nine wrong answers
  are clauses the graph lacks or has in excess. The fixes were chosen on these
  same questions, so they now work as a dev set: the system is frozen, and an
  honest next measure needs contracts it has never seen.

**Result.** As the spec expected, GraphRAG is far ahead on cross-document
questions (12 against 5 of 20) and level on single-passage ones, at a third
of plain RAG's cost and half its tokens. Every answer, cause and source is
in [the results report](evaluation/phase-6-results.md); both runs are
experiments in LangSmith.

## How phase 7 works

The same code now ships as one Docker image, and the whole system runs on a
local Kubernetes cluster made by [kind](https://kind.sigs.k8s.io/): the
services of the Compose setup (all but OpenSearch Dashboards), the API, and a
Job that loads the 30 contracts.
One script, `scripts/kind-up.sh`, does every step.

![Phase 7: from the repository to an answer on a local kind cluster](delivery-pipeline.svg)

- **One image, two commands (two images since phase 13).** The API pod runs
  `uvicorn`; the ingestion Job runs `python -m contract_graphrag.ingestion.pipeline`
  and stops. The image holds only the virtual environment, runs as a non-root
  user, and carries no `.env`, data or notes (`.dockerignore`). Phase 13 gave
  the Job its own image, so the API's leaves out the ingestion packages.
- **No secret in the repository.** The manifests name the Secret
  `contract-graphrag-secrets`; its values come from `.env` on your machine,
  written into the cluster by the script. In production a secret store
  (Vault, a cloud secret manager) would fill it instead.
- **The data stays on your machine.** `data/` is mounted into the kind node
  and read by the Job; it is never copied into the image.
- **The Job is safe to rerun and checks its own result.** It waits for
  OpenArch and Neo4j, runs the ingestion and the graph load (both update in
  place), and fails unless 30 contracts are in OpenArch and in Neo4j.
- **Kubernetes starts every pod at once,** so the API no longer needs Postgres
  at startup: `/health` reports "not ready" until Postgres answers, and every
  Neo4j query has a time limit (`NEO4J_QUERY_TIMEOUT_S`, a 504 past it).
- **CI.** On every push, GitHub Actions runs the offline tests and builds the
  image ([ci.yml](../.github/workflows/ci.yml)). No secret is needed. Nothing is
  deployed: there is no registry and no hosted cluster.

**Result.** On a fresh cluster, every pod was ready with no restart and the
Job finished in under 6 minutes with `30 contracts, 618 chunks, 0 failed`.
Through a port-forward, "Which contracts are governed by the laws of
Delaware?" was answered with two contracts and two checked sources, and the
follow-up "How many of them are there?" on the same thread with "2
contracts", so the Postgres memory works in the cluster too.

## How phase 9 works

The package is now grouped by domain, following the
[FastAPI best-practices layout](https://github.com/zhanymkanov/fastapi-best-practices):
one folder per thing the system does (`chat/`, `health/`, `ingestion/`) or
talks to (`openarch/`, `neo4j_db/`), and the pieces they share at the top
(see "Repository layout" below). Nothing a user sees changed: `/ask` and
`/health` take the same requests and give the same answers and status codes.

- **FastAPI wires the API.** `main.py` only opens the connections at start-up
  (the lifespan) and mounts two routers. Each endpoint asks for what it needs
  with `Depends`, and tests swap those for fakes with
  `app.dependency_overrides`. This replaces a hand-made `Services` object
  passed into the app.
- **The agent tools are plain LangChain `@tool` functions,** made once with
  the connections they use, in place of a wrapper written for the purpose.
- **The API never loads the ingestion code.** What both sides need (the
  graph schema, party-name normalization, the quote check, embeddings) moved
  to `graph_model/` and `embeddings.py`. A test starts the API in a fresh
  Python process and fails if any `contract_graphrag.ingestion` module was
  imported.
- **Moves kept their history.** Every move is its own commit, made with
  `git mv` and no edit, so `git log --follow` still shows where each file
  came from.
- **Tests mirror the source folders** (`tests/unit/chat/`,
  `tests/unit/ingestion/`...) and are now type-checked with ty, like the
  code. Fakes stand in for real types through `typing.cast`
  (`tests/fake_clients.py`).

**Result.** `make check` passes with 391 offline tests (375 before the phase).
The 33 free integration tests pass against Docker Compose. The image built
from the new layout starts with `uvicorn contract_graphrag.main:app`, and
`GET /health` answers 200 with Neo4j, OpenArch and Postgres all "ok".

## How phase 10 works

`GET /conversations/{thread_id}` returns a conversation saved by `POST /ask`:
each question with the answer and sources the client was given.

![Phase 10: reading a thread back](conversations-pipeline.svg)

- **No new storage.** The agent already saves every thread in Postgres
  (LangGraph's checkpointer). The repository reads it back the way the agent
  does before each question, `agent.get_state`, so no SQL of ours depends on
  LangGraph's table layout. It calls no LLM and no tool.
- **The same answer as `/ask`.** The agent saves the LLM's answer before the
  source check, so the check runs again on read, with the same two functions
  (`check_sources`, `shown_answer`) and the tool results of the conversation
  so far. A quote `/ask` dropped stays dropped.
- **Turns, not raw messages.** The agent's tool calls stay out: the client
  never saw them. A question that got no answer (504, 503 or 500) is kept
  with `answer: null`.
- **Errors in the dependency.** `valid_conversation` reads the thread before
  the route runs: 404 when nothing is saved, 503 when Postgres is down.

**Result.** An integration test sends two questions through `POST /ask` on
the real Postgres (scripted LLM, no cost) and reads them back: both turns
equal the `/ask` replies, the dropped source included. `make check` passes
with 409 offline tests.

## How phase 11 works

Two seams the code review asked for, with no change to what the API answers.

![Phase 11: the search behind an interface](storage-seams-pipeline.svg)

- **The search depends on an interface.** `vector_store.py` says what a
  vector store must do: one `search(vector, limit, doc_id, text)` method that
  returns `ChunkHit`s. It is a `typing.Protocol`, so any class with that
  method fits, with no base class to inherit. OpenArch is one implementation
  (`openarch/vector_store.py`); the unit tests use `FakeVectorStore`, with no
  HTTP at all. Moving the chunks to another vector database means writing one
  class; the agent's tools do not change.
- **Only the read side is behind it.** Ingestion still writes through
  `OpenArchClient` (uploads, Parquet files): another database would need its
  own loader anyway.
- **One HTTP client for the API.** In Kubernetes the API is a long-running
  pod. It used to build three HTTP clients, each with its own connection pool
  (OpenArch's was never closed). Now the lifespan opens one
  (`http_client.py`): one pool of reused connections, one cap on how many
  sockets the pod opens, and one place to close them when Kubernetes stops
  the pod. OpenArch, the embeddings client and the chat model all use it,
  each with its own time limit per request. It is built on `httpx2`, the HTTP
  library of the OpenAI SDK, which only accepts a client of that library.

**Result.** `make check` passes with 420 offline tests; the 35 free
integration tests pass; the API image on the Compose network answers
`GET /health` with Neo4j, OpenArch and Postgres "ok", and reads a saved
conversation back.

## How phase 12 works

The API writes one JSON line per event, so a log service (Datadog, Loki,
CloudWatch) can search them by field. Every line of a request carries its
`request_id`, and every line about a question carries its `thread_id`.

![Phase 12: one request, followed through its lines](logs-pipeline.svg)

- **One format for everything.** `logs.py` sets up
  [structlog](https://www.structlog.org) once, and routes the standard
  `logging` of uvicorn and the libraries through the same JSON renderer.
  Each line has `event`, `level`, `logger` and a UTC `timestamp`, plus the
  fields of the event (`status`, `tool_calls`, `reason`...).
- **A request id on every line.** A middleware binds `request_id`, the
  caller's `X-Request-ID` header when it sends one, else a new UUID, and
  sends it back in the response. FastAPI copies it into the worker thread
  that runs the route (`contextvars`), so lines written there carry it too.
  The middleware ends with one `request` line: method, path, status and
  duration.
- **Events, not sentences.** `POST /ask` logs `ask_received` (the
  question's length, never its text: it may hold client data),
  `source_dropped` for each quote the check rejected, then `ask_answered`
  (tool calls, sources kept and dropped) or `agent_stopped`. A question
  that fails also leaves `ask_failed` with its `thread_id`: the `request`
  line and the 500's traceback are written outside the route's thread, so
  they carry the `request_id` only, which joins them.
- **No local variables in tracebacks.** structlog can add each frame's
  variables to an exception; they held the question's text and, in a
  database driver's frames, passwords, so they are off, and a test checks
  that neither reaches the output.

To follow one request in the container's output:

```bash
docker logs <container> | grep '"request_id": "<id>"'
```

**Result.** A test sends one question through the app and reads its lines
back from the real output: four events, one `request_id`, the `thread_id` on
the question's lines, and the question's text nowhere. The API image on
Docker Compose writes every line, uvicorn's included, as JSON. `make check`
passes with 433 offline tests.

## How phase 13 works

The API image no longer carries what only the ingestion uses. Two images
come from one `Dockerfile`: the API's, and the ingestion Job's.

![Phase 13: the API image built without the ingestion packages](lean-image-pipeline.svg)

- **A dependency group for the ingestion side.** `pyarrow` (Parquet files,
  155 MB) and `liteparse` (PDF parsing, 32 MB) are imported only under
  `ingestion/`, so they moved from the project's dependencies to an
  `ingestion` group in `pyproject.toml`. `default-groups` keeps it installed
  by a plain `uv sync` or `uv run`, so nothing changes on a laptop.
- **Two targets, one file.** The build stage installs the locked packages
  without any group; the `ingestion` target adds the group, and the `api`
  target, the last one, leaves it out. A plain `docker build .` still gives
  the API.
- **Checked twice.** A test imports the API in a fresh interpreter where
  both packages are blocked, so an import added by mistake fails `make
  check`. CI builds both images and fails if the API image holds a package
  of the group; the list is read from `pyproject.toml`, so it lives in one
  place.
- **The Job gets its own image.** `k8s/ingest-job.yaml` runs
  `contract-graphrag-ingestion`; `scripts/kind-up.sh` builds and loads both.

```bash
docker build -t contract-graphrag .                                 # the API
docker build --target ingestion -t contract-graphrag-ingestion .    # the ingestion Job
```

**Result.** The API image is 495 MB, down from 760 MB in phase 12 (758 MB
in phase 7): its packages take 231 MB instead of 418 MB, and neither
`pyarrow`, `liteparse` nor the dev tools are in it. On Docker Compose it
answers `GET /health` with 200 and every service "ok". The ingestion image
imports the pipeline. `make check` passes with 440 offline tests.

## How phase 14 works

A small web page, served by the API at `/`, asks through `POST /ask` and
shows each answer with its sources: the contract (`doc_id`), the chunk, and
the quote, which the API has already checked against the contract's text.

![The page: a question, a follow-up on the same conversation, and the checked quotes](ui-screenshot.png)

![Phase 14: a question from the browser, answered with its sources](ui-pipeline.svg)

- **One file, no build step.** `ui/index.html` holds the HTML, the CSS and
  about a hundred lines of plain JavaScript: `fetch` and a few DOM calls are
  enough for one form and one list. No framework, no new dependency.
- **Served by the API itself.** `ui/router.py` sends the file from inside the
  package, so the image carries it; the page and the API share an origin, so
  there is no CORS to set up and no second container. `/` stays out of the
  OpenAPI schema: it is not part of the API's contract.
- **The conversation lives in the page.** The page keeps the `thread_id` of
  the last answer and sends it with the next question, so a follow-up such
  as "And which of those are governed by New York law?" continues the
  conversation; "New conversation" forgets it.
- **Text, never markup.** Answers come from a model and quotes from
  contracts, so the page sets them with `textContent` only: a quote holding
  `<img onerror=...>` is shown, never run. A test checks the page never
  writes markup.
- **Errors in place of an answer.** A 409, 503 or 504 shows the API's own
  message; a 500 says something went wrong, without details (spec 6.5).

**Result.** In headless Chrome, against the app with a fake agent (no cost):
a question gets its answer and sources, the follow-up carries the same
`thread_id`, a 504 and a 503 show their messages, and an answer made of HTML
tags shows as text. The screenshot above replays a real conversation saved
in phase 5 through the page, the two answers and six quotes as the agent
gave them. The API image serves the page and still answers `/health` on
Docker Compose. `make check` passes with 444 offline tests.

## Design notes

- **Chunk ids are stable UUIDs** (from the contract file name and the
  chunk's position), so phase 2 can link every extracted fact to its chunk.
- **OpenArch rules found along the way**, all recorded in the
  [phase 1 plan](plans/2026-12-02-phase-1-documents-to-chunks.md):
  chunk ids are global across documents; an unreadable Parquet is indexed as
  zero rows with no error (hence the check after each contract); document
  names are cut at 100 characters.
- **One clause node per category and contract**, with a stable id; when a
  category shows up in several chunks, the first proven quote is kept and
  the parties it binds or benefits are the union of all of them.
- **The ground truth is checked for what is missing, not for what is extra**
  (phase 2 plan, D3): CUAD itself misses clauses, so an extra fact is judged
  by hand rather than failed.
- **Known limitations**: some layout noise remains in the text
  ("Confidential Treatment" banners, paragraphs split by page breaks), and an
  overlap can start in the middle of a word.
