# Does a graph beat plain search on contracts? A published test, with DeepSeek

`project/` is [contract-graphrag](https://github.com/matuck40/contract-graphrag) by Matuck, commit 544f2a8, MIT licence, unchanged. An LLM reads 30 real contracts and builds a graph. Then 40 questions go to two agents: one can only search the text, the other can also use the graph. The gold answers come from lawyers' labels (CUAD, CC BY 4.0).

## Run

Docker Desktop must be running.

```bash
cd /Users/dc/dealroom/replicate_contracts
./run.sh free             # downloads and databases, costs nothing
source ~/.zshrc
./run.sh try              # DeepSeek reads one contract; compare the amount with Hyperbolic's usage page
./run.sh build            # DeepSeek reads all 30, and the graph is loaded
./run.sh ask              # 40 questions to both systems, then results/run1/report.md
./run.sh stop             # turns the databases off, deletes nothing
```

All paid steps together stop at $1. The estimate is $0.35 to $0.70. Every answer is saved: after a stop, start the same command again and only what is missing is paid for. `RUN=2 ./run.sh ask` asks all questions a second time, to see how much is chance.

## The rule, set before the run

The graph must beat plain search by at least 5 of the 20 questions across contracts. Otherwise we stop building graphs for dealroom.

## What differs from the original

| | Author | Here |
|---|---|---|
| LLM | gpt-5.4-mini | deepseek-v4-flash-0731 on Hyperbolic |
| Embeddings | text-embedding-3-small | Qwen3-Embedding-0.6B, on this Mac |
| Unclear answers judged by | Claude agents | DeepSeek, without knowing which system answered |
| Do the quotes support the answer? | judged | not judged |
| Time per question | 60 seconds | 300 seconds |
| LangSmith | yes | no |

`bridge.py` stands in for OpenAI, so the author's code needs no change. `build_graph.py` calls his functions, 8 at a time. `ask.py` replaces his LangSmith script and uses his agents, prompts and scoring rules.

## Limits

- 40 questions is few, and the 20 across contracts come from four patterns that suit the graph.
- The contracts are public, so the models may have seen them before.
