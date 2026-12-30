# Running contract-graphrag, step by step

Every step of the [README](../README.md#get-started)'s short path, with what
it prints and what it costs, then the local Kubernetes cluster and the
pages that show the data.

## The steps

Requirements: [uv](https://docs.astral.sh/uv/), Docker, and an OpenAI API key.

**1. Settings.** Copy the template and fill in the empty values (the OpenAI
key and the passwords you choose). `.env` is ignored by Git.

```bash
cp .env.example .env
```

**2. Services.** OpenArch (with MongoDB and OpenSearch), OpenSearch
Dashboards, Neo4j and Postgres:

```bash
docker compose -f infra/docker-compose.yml --env-file .env up -d
```

**3. Data.** Download `CUAD_v1.zip` from the
[CUAD page](https://www.atticusprojectai.org/cuad) and unzip it into
`data/raw/`, so that `data/raw/CUAD_v1/` exists. The 30 contracts used are
chosen by `src/contract_graphrag/ingestion/subset.py`.

**4. Ingest.**

```bash
uv sync
uv run python -m contract_graphrag.ingestion.ingest              # all 30
uv run python -m contract_graphrag.ingestion.ingest --only VITAMIN
```

It prints one line per contract (chunks, seconds) and the totals. Running it
again is safe: each contract is updated in place, never duplicated. After
sending a contract, the script checks that OpenArch's index holds exactly the
chunks sent, text by text, and reports the contract as failed if not.

**5. Search.**

```python
from contract_graphrag.chat.tools.search import search_chunks
from contract_graphrag.clients import embeddings_client
from contract_graphrag.config import get_settings
from contract_graphrag.http_client import TIMEOUT_S, open_http_client
from contract_graphrag.openarch.client import OpenArchClient
from contract_graphrag.openarch.config import get_openarch_settings
from contract_graphrag.openarch.vector_store import OpenArchVectorStore

settings = get_settings()
with open_http_client() as http:  # one HTTP client for OpenArch and OpenAI
    hits = search_chunks(
        "How can the agreement be terminated?",
        k=5,
        store=OpenArchVectorStore(OpenArchClient.from_settings(get_openarch_settings(), http)),
        openai_client=embeddings_client(settings, TIMEOUT_S, http),
        settings=settings,
    )
for hit in hits:
    print(f"{hit.score:.3f}  {hit.text[:80]}")
```

Pass `doc_id=` to search a single contract.

**6. Extract facts.** Reads the chunks saved by
`scripts/preview_chunks.py --all --save` (see below) and writes one graph per
contract to `data/interim/facts/`:

```bash
uv run python -m contract_graphrag.ingestion.extraction.extract --only VITAMIN
```

It prints the counts per node label and relationship type, every dropped
fact with its reason, and the tokens used. If the LLM fails on any chunk, the
contract is reported as failed and gets no graph, and the run goes on.

**7. Check the clauses.** The LLM reviews its own extraction: one small call
per extracted clause asks whether the passage answers the category's CUAD
question with yes. Clauses that do not fit are dropped. It reads
`data/interim/facts/`, writes the checked graphs to
`data/interim/facts_checked/`, and saves each verdict with its reason in
`data/interim/clause_checks/`:

```bash
uv run python -m contract_graphrag.ingestion.extraction.clause_check
```

Why a second pass: [docs/evaluation/clause-check.md](evaluation/clause-check.md).

**8. Evaluate against CUAD.** No LLM call. Writes
[docs/evaluation/phase-3-extraction.md](evaluation/phase-3-extraction.md):

```bash
uv run python -m contract_graphrag.evaluation.extraction_eval
```

**9. Load into Neo4j.** Needs the services of step 2 and the contracts
ingested in step 4 (each graph takes its contract's OpenArch id):

```bash
uv run python -m contract_graphrag.ingestion.graph.load          # add --reset to start from an empty graph
```

Steps 4 and 9 in one command, the one the Kubernetes Job runs: it waits for
the services, ingests, loads, and fails unless 30 contracts are in OpenArch
and Neo4j:

```bash
uv run python -m contract_graphrag.ingestion.pipeline
```

**10. Try the tools.** Runs the questions of the spec through the four
tools on the full graph (one embedding call per search, a fraction of a
cent) and writes [docs/evaluation/phase-4-tools.md](evaluation/phase-4-tools.md):

```bash
uv run python -m contract_graphrag.chat.tools.check
```

**11. Ask the agent.** Starts the API on port 8000: open
`http://localhost:8000/` to ask from the browser, or
`http://localhost:8000/docs` for Swagger. Each question costs a fraction of a cent (US$ 0.09 for the 40 of the evaluation):

```bash
uv run uvicorn contract_graphrag.main:app --env-file .env
curl -X POST localhost:8000/ask -H 'content-type: application/json' \
  -d '{"question": "Which contracts are governed by the laws of Delaware?"}'
curl localhost:8000/health
```

Send the returned `thread_id` with the next question to keep the
conversation, and read the whole conversation back with
`curl localhost:8000/conversations/<thread_id>`. Tracing is optional: with `LANGSMITH_TRACING=true` and a
`LANGSMITH_API_KEY` in `.env`, every question appears in
[LangSmith](https://smith.langchain.com) under the `contract-graphrag` project,
each LLM call with the exact messages and tools it was sent. `--env-file .env`
is what makes that work: the LangSmith library reads the process environment,
and the app's settings do not export `.env` there.

### Running it on kind (local Kubernetes)

Requirements: [kind](https://kind.sigs.k8s.io/) (`brew install kind`),
`kubectl`, the `data/` folder of step 3, the saved graphs of steps 6 and 7
in `data/interim/facts_checked/`, and `.env`. The cluster needs about 4 GB:
give Docker at least 6 GB and stop the Compose services first
(`docker compose -f infra/docker-compose.yml stop`).

```bash
scripts/kind-up.sh            # cluster, images, Secret from .env, k8s/, API (about 6 minutes the first time)
kubectl get pods              # six Running, mongodb-init and ingest Completed
kubectl logs job/ingest       # ends with "pipeline done: 30 contracts in OpenArch and Neo4j"
kubectl port-forward svc/api 8000:8000
```

Then ask as in step 11. Run the script again after changing `.env` or the
code: it rebuilds the images, rewrites the Secret and restarts the API. A
finished Job does not run again by itself: after changing the ingestion or
load code, or `k8s/ingest-job.yaml`, use `scripts/kind-up.sh --reload`
(a finished Job cannot be edited; after changing the `mongodb-init` Job, run
`kubectl delete job mongodb-init` first). If the Job fails, the script stops
and names the command for its logs. To remove everything:
`kind delete cluster --name contract-graphrag`.

### Reproducing the numbers

The LLM is used twice, in steps 6 and 7. Step 6 writes the facts: one call
per chunk, all 33 clause categories at once. Step 7 checks each extracted
clause: one call per clause, with one category and one passage. Everything
else is plain code.

| Step | LLM calls (30 contracts) | Cost |
|---|---|---|
| 6. Extract | about 650, one per chunk plus one per contract | about US$ 2.25 (US$ 0.075 per contract) |
| 7. Check | about 250, one per clause | far less: about 290k input and 13k output tokens |
| 8, 9 | none | free |

Both LLM steps save their output, so a rerun is cheap. `extract --skip-existing`
leaves out contracts that already have a graph. `clause_check` reuses a
verdict while the quote and the check prompt are unchanged, so a rerun makes
no call. Answers vary a little between runs even at `temperature=0`, so a
fresh run should land near the published numbers, not on them.

## Looking at the results

**The chunks, before they are sent.** A local page shows every chunk of the
30 contracts with its section title and size:

```bash
uv run python scripts/preview_chunks.py --all --save   # writes data/interim/chunks/*.json
uv run python scripts/view_chunks.py                   # writes data/interim/chunks.html
open data/interim/chunks.html
```

![Chunk viewer: list of contracts](images/chunk-viewer-contracts.png)

The part of a chunk that repeats the end of the previous one (the overlap)
is highlighted:

![Chunk viewer: overlap between two chunks](images/chunk-viewer-overlap.png)

**The chunks, once indexed.** OpenSearch Dashboards
(http://localhost:5601, index `nuxeo_embeddings`) shows the chunks with
their contract and text (the screenshot is from phase 1, with 621 chunks; the
semicolon fix of phase 2 brought the count to 618):

![OpenSearch Dashboards: the chunks of the 30 contracts (phase 1)](images/opensearch-all-chunks.png)
