# contract-graphrag: spec (draft)

## 1. Problem

Legal analysts answer questions over hundreds of contracts: who signed what,
which agreements expire when, which clauses repeat across counterparties.
Many of these questions depend on facts spread across many documents and
many entities.

Plain RAG retrieves the top-k chunks most similar to the question. That works
when the answer lives in one passage, but fails on questions that aggregate,
count or connect facts across documents, because no single chunk holds the
answer. Putting every document in the prompt would work, but it is expensive
and does not scale.

GraphRAG adds a knowledge graph built once at ingestion: entities and
relations extracted from every chunk, each linked to its source chunk.
At question time the agent combines retrieved chunks with graph facts,
which cost no LLM tokens to traverse.

Success criterion: on the CUAD golden set, split into single-passage and
cross-document questions, GraphRAG matches plain RAG on the first group
and beats it on the second, with every answer citing its source chunks.

## 2. Scope (v1)

v1 must prove one claim end to end: on cross-document questions, GraphRAG
answers better than plain RAG, and every answer cites its sources.

### In
- Data: 20 to 30 contracts from CUAD v1 (PDF), with the CUAD annotations as ground truth.
- Ingestion as a script: LiteParse (PDF to Markdown), chunking (by contract section,
  with a size cap) and embedding (OpenAI `text-embedding-3-small` with `dimensions=1024`, the vector size fixed in the OpenArch index) in our code, chunks and vectors stored in OpenArch, LLM
  extraction with a fixed schema, normalization, upsert to Neo4j.
- Provenance: every relation stores the ID of its source chunk; extracted facts
  whose quote does not appear verbatim in the chunk are discarded, and a second
  LLM pass drops clauses that do not fit their CUAD category (phase 3).
- Agent (Deep Agents) with three tools: vector search on OpenArch, prebuilt
  Cypher queries on Neo4j, conversation memory on Postgres.
- REST API: POST /ask returns an answer and its sources.
- Evaluation: CUAD golden set split into single-passage and cross-document
  questions, plain RAG vs GraphRAG, results and traces in LangSmith.
- Delivery: Docker images on local Kubernetes, GitHub Actions running pytest
  and building the image.

### Out (and why)
- SharePoint connector: files are read from a local folder; the result is the same.
- User interface: the API is tested through Swagger and curl.
- Text-to-Cypher: the agent only calls prebuilt queries, which are predictable.
- Vector search on graph nodes: v1 enters the graph by entity name; node
  embeddings are v2.
- Per-user permissions: every user sees every document.
- Async ingestion (Redis, queues): ingestion runs as a one-off script.
- Conflict rules across documents: the agent shows both versions with their
  sources; "latest document wins" is v2.

## 3. Architecture

![Architecture (C4 level 2)](architecture.svg)

Editable source: [`architecture.drawio`](architecture.drawio) (open it in draw.io).

## 4. Graph schema

The knowledge graph is a property graph in Neo4j: nodes and relationships, both
carrying properties. The schema is fixed. The extraction LLM may only create the
node labels, relationship types and properties below, and the Python validation
layer (Pydantic) rejects anything else before it reaches Neo4j.

### 4.1 Diagram

![Graph data model](graph-model.svg)

### 4.2 Nodes

| Node | Represents | Properties | CUAD source | Unique key |
|---|---|---|---|---|
| `Contract` | One contract document (one PDF) | `doc_id` (OpenArch document ID), `title`, `contract_type`, `agreement_date`, `effective_date`, `expiration_date` (null when the term is not a calendar date), `term_text`, `auto_renew`, `notice_period_days` | Document Name, Agreement Date, Effective Date, Expiration Date, Renewal Term, Notice Period to Terminate Renewal | `doc_id` |
| `Party` | A company or person that signs a contract | `name` (normalized), `aliases` | Parties | `name` |
| `Clause` | One rule inside a contract | `clause_id`, `category` (one of the 33 CUAD clause categories), `text` (verbatim quote), `chunk_id` | The 33 clause categories (Non-Compete, Exclusivity, License Grant, Cap on Liability, ...) | `clause_id` |
| `Jurisdiction` | The law that governs the contract | `name` (normalized, e.g. "New York") | Governing Law | `name` |

### 4.3 Relationships

Every relationship stores `chunk_id`, the chunk it was extracted from.

| Relationship | From → To | Extra properties | Meaning | Example (Excite / Vitamin Shoppe sponsorship) |
|---|---|---|---|---|
| `PARTY_TO` | Party → Contract | `role` | The party signed the contract under this role | Vitamin Shoppe is `PARTY_TO {role: "Client"}` |
| `HAS_CLAUSE` | Contract → Clause | | The contract contains this clause | The contract has a Cap on Liability clause |
| `BINDS` | Clause → Party | | The clause imposes an obligation or restriction on the party | Anti-Assignment binds both parties |
| `BENEFITS` | Clause → Party | | The clause grants a right or protection to the party | The User Data license benefits Excite |
| `GOVERNED_BY` | Contract → Jurisdiction | | The contract is interpreted under this law | Governed by California law |
| `AMENDS` | Contract → Contract | | The newer document changes the older one | Federated Second Amendment amends the Services Agreement |

Mutual clauses (both parties bound and both protected) get one `BINDS` and one
`BENEFITS` edge per party. A party the clause does not mention gets no edge.

### 4.4 Allowed triples

`(Party)-[:PARTY_TO]->(Contract)`, `(Contract)-[:HAS_CLAUSE]->(Clause)`,
`(Clause)-[:BINDS]->(Party)`, `(Clause)-[:BENEFITS]->(Party)`,
`(Contract)-[:GOVERNED_BY]->(Jurisdiction)`, `(Contract)-[:AMENDS]->(Contract)`.
Neo4j does not enforce triples; the Python layer does. Neo4j enforces only the
uniqueness constraints in 4.2.

### 4.5 Design decisions

| # | Decision | Choice | Why | Alternative rejected |
|---|---|---|---|---|
| 1 | What becomes a node | Things shared across contracts that someone will want to cross (parties, laws, clauses) | Cross-document questions become graph traversals | Everything as contract properties: no traversal, the graph adds nothing over RAG |
| 2 | Dates and terms | Properties of `Contract` | A date describes one contract and connects to nothing; filtering a property is direct | `Date` nodes |
| 3 | Clauses | `Clause` node with the verbatim quote | Keeps the proof for citation and lets the clause point to the parties it binds or benefits | 33 booleans on `Contract` (`has_non_compete`): loses the quote and the direction |
| 4 | Clause category | Property of `Clause` | Filtering by category answers "which contracts have X" | Shared `ClauseType` nodes: one more hop with no gain |
| 5 | Governing law | `Jurisdiction` node | Normalization in one place ("NY", "State of New York" → one node); 81 of 510 contracts share New York | Property of `Contract`: equally valid, the weakest choice in the model |
| 6 | Clause direction | `BINDS` and `BENEFITS`, both for mutual clauses | Answers "in which contracts did company X accept a non-compete" | Clause without direction; `RESTRICTS` (misleading for licenses) |
| 7 | Party role | Property of `PARTY_TO` | The same company is Licensor in one contract and Licensee in another | Role on `Party` |
| 8 | Aliases | Resolved inside each contract | "Client" or "the Company" means a different party in each contract | Global alias table |
| 9 | Provenance | `chunk_id` on every relationship and clause | Citations in answers, verbatim-quote check at ingestion, link between RAG chunks and graph facts | None |
| 10 | Versions | `AMENDS` between contracts | Real case in CUAD (Federated: agreement, amendment, second amendment) | Treat amendments as unrelated contracts |
| 11 | Expiration | `term_text` always, `expiration_date` only when computable | Most CUAD expirations are relative ("ten years from the Effective Date") or event-based | Force a date |
| 12 | Coverage | Only what CUAD annotates | Every extracted fact can be scored against ground truth | Products, territories, amounts: no ground truth in v1 |

### 4.6 Worked example

The Excite / Vitamin Shoppe sponsorship agreement (CUAD) produces 1 `Contract`,
2 `Party`, 1 `Jurisdiction` and 4 `Clause` nodes, connected by 23 relationships:
2 `PARTY_TO`, 1 `GOVERNED_BY`, 4 `HAS_CLAUSE` and 16 `BINDS`/`BENEFITS` (the License Grant clause holds a one-way User Data license and a mutual trademark license, so it binds and benefits both parties).
Its term ends after a redacted number of ad impressions, so `expiration_date`
is null and `term_text` holds the clause.

## 5. Agent tools

The agent (Deep Agents on LangGraph) answers a question by choosing, step by
step, which tool to call next, or deciding it can already answer. There is no
fixed pipeline. It has four tools: one for text retrieval and three for the
graph, each starting from a different entry point.

| # | Tool | Starts from | Returns | Pattern |
|---|---|---|---|---|
| 1 | `search_chunks(query, k=5, doc_id=None)` | A question | The top-k most relevant chunks: `text`, `chunk_id`, `doc_id`, `score`. With `doc_id`, searches inside one contract only. The question is embedded with the same model used at ingestion, and OpenArch runs a hybrid query (vector plus full text) | Hybrid retrieval (plain RAG), on OpenArch |
| 2 | `get_graph_context(chunk_ids, hops=2)` | Chunks returned by tool 1 | Graph facts extracted from those chunks and their neighbours up to `hops` relationships away, as short statements, plus the source `chunk_id`s | Vector search followed by graph traversal (equivalent to `VectorCypherRetriever` in `neo4j-graphrag`) |
| 3 | `filter_contracts(party=None, clause_category=None, side=None, jurisdiction=None, expires_before=None, expires_after=None, limit=20)` | Filters | `count` and a short list of matching contracts (`doc_id`, `title`, the other parties, jurisdiction, and the `chunk_ids` that prove the match: the matching clauses, else the party's or the law's fact; and `quotes` to cite word for word, at most 300 characters each: the matching clauses' text, or the sentence of the chunk that names the party or the law). No full contract text | Prebuilt Cypher query |
| 4 | `get_contract_details(doc_id)` | One known contract | Everything the graph holds about it: properties, parties with roles, clauses with category, verbatim quote, `chunk_id`, and the parties each clause binds or benefits, jurisdiction, amendments in both directions | Prebuilt Cypher query |

`side` in tool 3 is `"BINDS"` or `"BENEFITS"` and only applies with `party`.

### 5.1 How the graph is used

1. Context for retrieved text (tool 2): a chunk about user data gains which
   contract it belongs to, who signed it and which law governs it.
2. Counting and aggregation across contracts (tool 3): which contracts share a
   party, a clause type or a jurisdiction, and how many.
3. Full picture of one contract (tool 4): all extracted clauses at once, which
   top-k retrieval cannot guarantee.

### 5.2 Typical paths

| Question | Path |
|---|---|
| Who owns the user data in the Vitamin Shoppe agreement? | 1 → answer |
| How many contracts bind Excite to an anti-assignment clause? | 3 → answer |
| What obligations does Excite have in contracts governed by California law? | 3 → 4 for each → 1 with `doc_id` if a quote needs context → answer |
| Vague question with no company name | 1 → 2 → 4 if one contract dominates → answer |

### 5.3 Rules for tool design

- Few tools with clear boundaries; each description says when to use it and when not to.
- Responses are short and structured (JSON); tool 3 returns a list, never full contracts.
- Every response carries `chunk_id`s so the final answer can cite its sources.
- Graph tools are fixed Cypher queries with parameters; the LLM never writes Cypher in v1.
- Errors are returned as readable messages (for example an unknown `clause_category` lists the valid ones).

### 5.4 What is not a tool

- Conversation memory: LangGraph's checkpointer (`PostgresSaver`) saves and
  reloads the conversation state for each `thread_id` automatically; the agent
  never calls it.
- Step limit: LangGraph's `recursion_limit` caps the number of steps per
  question so the agent cannot loop indefinitely (value set in section 9).

### 5.5 References

- `neo4j-graphrag` (official Neo4j Python package): VectorRetriever,
  VectorCypherRetriever, Text2CypherRetriever and ToolsRetriever. Its retrievers
  are not used directly because the vectors live in OpenArch, not in Neo4j, and
  Deep Agents already routes between tools; the tools follow the same patterns.
- Anthropic, "Writing effective tools for agents — with agents" (2025): choosing
  which tools to build, clear boundaries, meaningful and token-efficient
  responses, careful descriptions.

## 6. API

The API is the only way into the system at question time. It is built with
FastAPI, which validates inputs from type hints and serves interactive docs
(Swagger) at `/docs`. Ingestion is not exposed: in v1 it runs as a script.

### 6.1 Endpoints

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/ask` | Ask a question; returns the answer and its sources |
| `GET` | `/health` | Report whether the API and its dependencies are reachable |
| `GET` | `/conversations/{thread_id}` | Read back a conversation: each question with the answer and sources it got |
| `GET` | `/` | The web page: asks through `POST /ask` and shows the answer with its sources (phase 14; not in the OpenAPI schema) |

### 6.2 `POST /ask`

Request:

```json
{
  "question": "How many contracts bind Excite to an anti-assignment clause?",
  "thread_id": "abc123"
}
```

- `question` (string, required, 1 to 2,000 characters).
- `thread_id` (string, optional). Same `thread_id` = same conversation: the
  agent sees the previous turns. If absent, the API creates one and returns it.

Response `200`:

```json
{
  "answer": "Three contracts: the sponsorship agreements with Vitamin Shoppe, NetGrocer and GSV.",
  "sources": [
    {"doc_id": "vitaminshoppe_1999", "chunk_id": "vs_c077", "quote": "Neither party may assign this Agreement..."}
  ],
  "thread_id": "abc123"
}
```

- `sources` lists every chunk the answer relies on, with the verbatim quote.
  An answer with no sources says so explicitly.

### 6.3 `GET /health`

Response `200` when everything is reachable, `503` otherwise:

```json
{"status": "ok", "neo4j": "ok", "openarch": "ok", "postgres": "ok"}
```

Kubernetes uses it for readiness and liveness probes: traffic is held while a
dependency is down, and the container is restarted if the API stops responding.

The connections are opened when the API starts: if Neo4j or Postgres is down
at that moment, the API does not start and Kubernetes restarts it until the
dependency is back. A dependency lost later gives `503` and is reconnected
on its own.

### 6.4 `GET /conversations/{thread_id}`

Response `200`, the turns in the order they were asked:

```json
{
  "thread_id": "abc123",
  "turns": [
    {
      "question": "How many contracts bind Excite to an anti-assignment clause?",
      "answer": "Three contracts: the sponsorship agreements with Vitamin Shoppe, NetGrocer and GSV.",
      "sources": [
        {"doc_id": "vitaminshoppe_1999", "chunk_id": "vs_c077", "quote": "Neither party may assign this Agreement..."}
      ]
    },
    {"question": "And under New York law?", "answer": null, "sources": []}
  ]
}
```

- Each turn has the answer and sources `POST /ask` returned: the sources are
  checked again, with the same rule, against what the tools returned in the
  conversation up to that turn.
- A question `POST /ask` gave no answer to (`504`, `503` or `500`) is kept,
  with `answer: null`: the question is saved before the agent runs.
- The agent's tool calls are not shown: the client never saw them.
- `404` when nothing is saved under that `thread_id`.

### 6.5 Errors

| Code | When |
|---|---|
| `404` | `GET /conversations/{thread_id}` for a `thread_id` with nothing saved |
| `422` | Invalid request (missing or empty `question`, or over 2,000 characters); generated by FastAPI |
| `409` | A question arrives for a `thread_id` that is still answering one; two runs on one thread would each save over the other's memory |
| `503` | Neo4j, OpenArch or Postgres unreachable |
| `504` | The agent exceeded the time limit or the step limit, or a graph query exceeded its own time limit |
| `500` | Unexpected error; details go to the logs and LangSmith, never to the client |

### 6.6 Configuration

The API reads its dependencies from environment variables: a local `.env`
file (ignored by Git) in development, a Kubernetes Secret in the cluster.
Keys never appear in code or in the repository.

| Variable | Used for |
|---|---|
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY` | Chat model used by the agent and by extraction |
| `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS` (1024), `OPENAI_API_KEY` | Embedding model for chunks (ingestion) and questions (query time); must be the same in both |
| `OPENARCH_URL` | OpenArch REST API (chunks and vector search) |
| `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` | Knowledge graph |
| `NEO4J_QUERY_TIMEOUT_S` (10) | Time limit for each graph query of the tools (added in phase 7) |
| `POSTGRES_URL` | Conversation memory (LangGraph checkpointer) |
| `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | Traces and evaluation results |
| `AGENT_TIMEOUT_S`, `AGENT_RECURSION_LIMIT` | Time and step limits per question |

OpenArch does not compute embeddings: the pipeline embeds chunks at ingestion and the API embeds each question with the same model before searching.

## 7. Deployment

### 7.1 Two phases

1. Development: every service runs with Docker Compose (`docker-compose.yml`,
   one command: `docker compose up`). Fast to change and debug.
2. Delivery: the same images run on a local Kubernetes cluster once the system
   works end to end with Compose.

### 7.2 Services and images

| Service | Image | Kubernetes object | State |
|---|---|---|---|
| API (FastAPI + agent) | Own image, built from this repository | Deployment + Service | Stateless except for the in-process 409 lock: one replica (phase 7, D4) |
| Ingestion | Same own image, different command | Job (runs once, then exits) | Stateless |
| OpenArch | Official OpenArch images (as in its Compose file) | Deployment + Service; MongoDB and OpenSearch as StatefulSets | Stores chunks and vectors: persistent volumes |
| Neo4j | Official `neo4j` image | StatefulSet + Service | Persistent volume |
| Postgres | Official `postgres` image | StatefulSet + Service | Persistent volume |
| LLM | External API | none | Outside the cluster |

### 7.3 Local cluster and manifests

- Cluster: kind (Kubernetes in Docker), which also runs in GitHub Actions.
- Manifests: plain YAML in `k8s/`, applied with `kubectl apply -f k8s/`.
  No Helm in v1.
- Secrets: API keys and passwords go into a Kubernetes Secret created from the
  local `.env`; never committed.
- Probes: the API Deployment uses `GET /health` for readiness. Liveness only
  checks that the port answers (phase 7): `/health` also checks Postgres, and
  a Postgres outage must not restart the API.
- One command: `scripts/kind-up.sh` creates the cluster, loads the images
  (one image until phase 13, then the API's and the Job's), writes the Secret from `.env` and applies `k8s/` (added in phase 7).

### 7.4 Done when

`kubectl apply -f k8s/` on a fresh kind cluster brings up all services, the
ingestion Job finishes with the 30 contracts loaded, and `POST /ask` answers
through a port-forward.

## 8. Testing and evaluation

Tests check that the code does what it was written to do (pass or fail).
Evaluation measures how good the system is (scores). Both are needed: the LLM
is not deterministic, so answer quality cannot be a pass/fail test.

### 8.1 Tests (pytest)

| Level | What it covers | Runs against |
|---|---|---|
| Unit | Name normalization ("ACME", "Acme Inc." → one entity); Pydantic validation (relationship outside the schema is rejected); verbatim-quote check (a quote not found in its chunk is discarded); date parsing; parameter handling of the prebuilt Cypher queries | Pure Python, no network |
| Integration | Each graph tool on a small known graph (the Vitamin Shoppe contract loaded as a fixture); `POST /ask` and `GET /health` with the agent mocked, checking status codes and response shape | Neo4j test container; FastAPI test client |

### 8.2 Continuous integration (GitHub Actions)

On every push and pull request:

1. Install dependencies with `uv` and run the unit tests.
2. Start a Neo4j service container and run the integration tests.
3. Build the Docker image of the API; on `main`, tag it with the commit hash.

The workflow fails if any step fails. Evaluation does not run on every push
(it calls the LLM and costs money); it runs on demand.

### 8.3 Evaluation

Three measurements, all recorded in LangSmith as experiments so runs can be compared.

| # | Measures | How | Metric |
|---|---|---|---|
| 1 | Extraction quality | Graph contents compared with CUAD annotations, contract by contract: parties, dates, governing law, clause categories found | Precision and recall per field |
| 2 | Answer quality | Golden set in two groups, single-passage and cross-document; plain RAG (tool 1 only) vs GraphRAG (all tools), same LLM and same questions | Correct answers per group; for counts and lists, exact match |
| 3 | Source quality | Whether each cited chunk actually contains the evidence for the claim | Share of correct citations |

Golden set: single-passage questions come from CUAD annotations directly
("What law governs contract X?"); cross-document questions are generated by a
script that aggregates the annotations ("How many contracts in the subset
include a non-compete clause binding Excite?"), so their answers are exact.
Extraction health metrics are reported alongside: duplicate entity rate and
share of extracted facts discarded by the quote check.

Expected result: both systems close on single-passage questions; GraphRAG
clearly ahead on cross-document questions.

Measured in phase 6 ([results](evaluation/phase-6-results.md)), 40 questions,
`gpt-5.4-mini`. Run 1: plain RAG 19 + 4, GraphRAG 17 + 9 (single-passage +
cross-document). Run 2, after two fixes chosen from run 1's failures: plain
RAG 18 + 5, GraphRAG 19 + 12, with 84% of GraphRAG's sources supporting their
claim (69% for plain RAG). Extraction (measurement 1): party recall 95%,
clause precision 78% and recall 72%.

## 9. Development phases

The work is split into phases, not dates. Each phase ends with a "done when"
that can be checked; the next phase starts only after it passes.

Order: the phases follow the data flow, from documents to answers, and start
with OpenArch on purpose. It is the least known component and everything
downstream (extraction, graph, tools, agent, API) depends on chunks with stable
IDs. If it fails, the fallback in 9.2 changes the design early, when that is
still cheap. The API comes after the tools, when it has something real to call.

![Development phases](phases.svg)

| Phase | Build | Done when |
|---|---|---|
| 1. Documents to chunks | Docker Compose with OpenArch, Neo4j and Postgres; embedding model via API (`text-embedding-3-small`); script that selects the 30 contracts; LiteParse → chunking by section with a size cap → embedding → Parquet file with `id`, `text`, `vector` per chunk → upload to OpenArch as an embeddings document under the contract | The Vitamin Shoppe contract is chunked in OpenArch and `search_chunks` returns its chunks, also filtered by `doc_id` |
| 2. Chunks to facts | Pydantic models for the schema (section 4); extraction prompt; LLM extraction on one contract; verbatim-quote check; unit tests | The Vitamin Shoppe extraction matches section 4.6 (1 contract, 2 parties, 1 jurisdiction, 4 clauses, 23 relationships) and the tests pass |
| 3. Facts to graph | Clause check (second LLM pass, added after the first evaluation); normalization; Neo4j constraints and `MERGE` load; ingestion of the 30 contracts; extraction evaluation (8.3, measurement 1) | Graph loaded; precision and recall per field reported; duplicate rate known |
| 4. Graph to tools | The four tools (section 5) with their descriptions; integration tests on the fixture graph | Each tool returns the shapes shown in section 5 on the fixture and on the full graph |
| 5. Tools to answers | Agent (Deep Agents) with the four tools; Postgres checkpointer; FastAPI `/ask` and `/health`; LangSmith tracing | `curl` answers the example questions in 5.2 with sources, and the traces show the tool path |
| 6. Answers to evidence | Golden set script (single-passage and cross-document); plain RAG baseline; evaluation runs (measurements 2 and 3) | Both systems scored in LangSmith; results table written |
| 7. Delivery | Dockerfile; GitHub Actions (tests and image build); kind manifests in `k8s/`; ingestion as a Job | Section 7.4 passes on a fresh kind cluster and CI is green |
| 8. Code quality | Ruff (lint, format, security rules) and ty in `pyproject.toml`; a Makefile; CI runs `make check` | `make check` exits 0 locally and in CI, with no behavior change (the same tests pass) |
| 9. Restructure | Packages by domain, following the FastAPI layout the review pointed to; clients through `Depends`; LangChain's `@tool`; tests mirror the packages and use `dependency_overrides` | Same behavior with the new layout; `make check` passes, `tests/` included in the type check |
| 10. Conversations | An endpoint that returns a conversation's messages from the checkpointer | A client can read back a thread it wrote with `POST /ask` |
| 11. Storage seams | A vector store interface (OpenArch is one implementation); one shared HTTP client | The tools depend on the interface; a fake store runs the unit tests |
| 12. Logs | Structured logs (one JSON line per event, with the thread id) | A request can be followed through the logs |
| 13. Lean image | An API-only Docker image, without the ingestion dependencies; CI builds it | The image runs the API and is smaller than in phase 7 |
| 14. UI | A small web page that calls `/ask` and shows the sources | A question can be asked and answered from the browser |
| 15. Presentation | README with diagram, how to run and the results table | Repository ready to share |

### 9.1 Defaults

- `AGENT_RECURSION_LIMIT`: 12 steps per question.
- `AGENT_TIMEOUT_S`: 60 seconds per question.
- `k` in `search_chunks`: 5, tuned during evaluation (range 3 to 10).
- `hops` in `get_graph_context`: 2.

### 9.2 Main risk and fallback

OpenArch is new: it does not chunk or embed; it stores chunks and vectors that
the pipeline uploads (Parquet) and searches them (vector, full text or hybrid,
with filters). If uploading embeddings or filtering by document takes a
disproportionate effort, chunks and vectors
move to a Neo4j vector index (the `neo4j-graphrag` VectorRetriever pattern), the
rest of the design stays the same, and the change is recorded in this spec.

### 9.3 Branching

GitHub Flow: `main` always works; each phase is a short-lived branch
(`phase/1-documents-to-chunks` ... `phase/15-presentation`), merged into `main`
by pull request once its "done when" passes and CI is green. Small fixes go on
their own short branches. `v1.0` is tagged after phase 15.

![Branching](branches.svg)
