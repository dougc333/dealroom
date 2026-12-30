# Does an ontology with a knowledge graph work? A published test, replicated

From the paper *A Benchmark to Understand the Role of Knowledge Graphs on LLM Accuracy for Question Answering on Enterprise SQL Databases* (Sequeda, Allemang, Jacob, 2023, arXiv 2311.07509). Data: github.com/datadotworld/cwd-benchmark-data, Apache 2.0 licence, in `src/`.

An insurance company: 13 tables, an ontology, a mapping from tables to graph, 44 questions, and a gold query for each in SQL and in SPARQL (the query language for graphs).

| Part | Made by | File |
|---|---|---|
| Ontology | people | `src/ontology/insurance.ttl` |
| Knowledge graph | code, from the tables and the mapping | `graph.nt` |
| Queries | **LLM**, from the question and either the tables or the ontology | `t/sql`, `t/graph` |
| Gold answers | people | `gold.json` |

## Run

```bash
cd /Users/dc/dealroom/replicate_acme
uv run --with rdflib python gold.py              # do the gold queries run? free
uv run --with rdflib python score.py claude      # score the queries Claude wrote. free
python3 ask.py                                   # DeepSeek writes the queries, about 3 cents
uv run --with rdflib python score.py deepseek
```

## Result, December 28, 2026

| | From the tables (SQL) | With ontology and graph |
|---|---|---|
| Paper, GPT-4 (2023) | 16.7% | 54.2% |
| Claude Sonnet, one run | 35 of 44 (80%) | 39 of 44 (89%) |

Right = every gold column is in the answer, row for row. Extra columns and other names don't count as errors.

## Changed, compared with the published files

- The mapping writes `PolicyHolder-1` in one place and `Policy-Holder-1` in another, so the link led nowhere. Now it's the same name. The same for `UnderwritingAssessment`.
- The gold graph queries call a service of data.world. Here they ask the local graph.
- Dates have the type that the ontology gives them. One gold graph query then finds nothing, because it reads dates as text; its gold SQL query is used instead.

## Limits

- The data is tiny: 2 policies and 2 claims. A wrong query can give the right answer by luck.
- The difference between 35 and 39 is four questions in one run. That can be chance.
- The graph is made from tables, not from documents. That part needs another test.
