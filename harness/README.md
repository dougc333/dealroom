# The agent harness

Claude works through the data room **media-recap** with your search tools. The harness decides the order, the money and what counts as proof, and keeps a trace of every step.

## Use it

On the page: start the search app and open http://127.0.0.1:8771/agent

    python3 search_app/server.py

In the terminal, from the `dealroom` folder:

    python3 -m harness.run ask "Who owns the Iron Vanguard franchise?" --cap 0.25
    python3 -m harness.run review "Find the red flags for a buyer" --topics 3 --cap 2

Only the tools, by hand in Claude Code (no harness: no limit, no trace):

    claude mcp add dealroom -- python3 /Users/dc/dealroom/harness/mcp.py

It needs Claude Code, signed in. No other packages.

## The files

| File | What it does |
|---|---|
| `room.py` | The tools: BM25, exact search (rg), reading, Word tables, the Excel tools. `prove()` checks a quote. |
| `mcp.py` | Offers the tools to Claude. |
| `claude.py` | Starts one Claude with a dollar limit and only the room's tools. |
| `run.py` | The order of the agents, their instructions, the trace, and the data for the page. |
| `money.py` | The total limit. |
| `config.json` | The limit, the models, how many workers run at once. |
| `runs/` | One folder per run: `run.json`, `steps.jsonl` (the full trace), `report.md`. Not in git. |

## The limit

`total_cap_usd` in `config.json` is for **all runs together**. An agent's share is set aside before it starts and replaced by the real cost afterwards. Claude Code stops at 85% of the share, because it finishes the call in which it passes the limit. The cost is Claude Code's own estimate, so the bill can differ slightly.

## The rules

- A finding is only saved when its quote is word for word in the file.
- "It's missing" needs the words that would be there. The code searches the whole room for them again.
- Claude can't open other files, the terminal or the web. It can't see `task.json` or the test questions.
- `run_analysis` (Python on a workbook) is left out on purpose: files from strangers and free Python don't go together.

## Tests, free

The unit tests, about 5 seconds. They build a small room and need neither the full index nor Claude Code:

    python3 -m unittest tests.test_harness

Two slower checks on the full room:

    python3 harness/tests/test_tools.py    # the tools on all 2,600 files
    python3 harness/tests/test_run.py      # the real Claude Code against a fake server
