# Dealroom sites

Every site of the project on this Mac: address, what it's for, start command. Written from `sites.json` by `python3 /Users/dc/dealroom/start_page/server.py readme`; change `sites.json`, not this file.

## Start page

http://127.0.0.1:8560 shows which of these sites are running.

```bash
python3 /Users/dc/dealroom/start_page/server.py
```

## React sites

### Data room search

- Address: http://127.0.0.1:8771
- How BM25 works: http://127.0.0.1:8771/bm25
- Where answers get lost: http://127.0.0.1:8771/pipeline
- Beam search flow: http://127.0.0.1:8771/beam
- MCTS flow: http://127.0.0.1:8771/mcts
- Switch the model boxes: http://127.0.0.1:8771/bm25-models
- Colab benchmarks: http://127.0.0.1:8771/benchmarks
- Excel tools experiment: http://127.0.0.1:8771/excel
- Compare search systems: http://127.0.0.1:8771/compare
- What it's for: See how BM25 works, step through greedy, beam search and MCTS, and compare search systems and models on 370 questions.
- Folder: search_app

```bash
P=/Users/dc/dealroom/.venv/bin/python; [ -x $P ] || P=python3; exec $P /Users/dc/dealroom/search_app/server.py
```

### Tasks dashboard

- Address: http://127.0.0.1:8770
- What it's for: The 12 Harvey tasks: file lists, answer-key results, saved runs, and runs with your model.
- Folder: tools/tasks_ui and tools/tasks_server.py

```bash
cd /Users/dc/dealroom && python3 tools/tasks_server.py --port 8770
```

### Review app

- Address: http://127.0.0.1:8765
- What it's for: Read the documents of every deal, with risks, consents, spreadsheets, summaries and a search over all of them.
- Folder: review-app

```bash
cd /Users/dc/dealroom; P=/Users/dc/dealroom/.venv/bin/python; [ -x $P ] || P=python3; exec $P review-app/server.py
```

### Spreadsheet workbench

- Address: http://127.0.0.1:8769
- What it's for: Five ways for an agent to read Excel files, plus Word and PowerPoint search, with the exact tool calls shown.
- Folder: tools/xlsx_workbench_ui and tools/xlsx_workbench_server.py

```bash
cd /Users/dc/dealroom && python3 tools/xlsx_workbench_server.py --port 8769
```

### BM25 search

- Address: http://127.0.0.1:8768
- What it's for: Plain keyword search over the Word and PowerPoint files.
- Folder: tools/bm25_ui and tools/bm25_server.py

```bash
cd /Users/dc/dealroom && python3 tools/bm25_server.py --port 8768
```

### Colab jobs

- Address: http://127.0.0.1:8772
- What it's for: Start the multi-agent tests on a Colab GPU, watch them, and compare the results.
- Folder: colab_app

```bash
python3 /Users/dc/dealroom/colab_app/server.py
```

### Hill climber

- Address: http://127.0.0.1:8774
- What it's for: Watch hill climbing find better search settings, on dev rooms and test rooms.
- Folder: climber

```bash
P=/Users/dc/dealroom/.venv/bin/python; [ -x $P ] || P=python3; exec $P /Users/dc/dealroom/climber/server.py
```

## Plain web pages

### Beam search and MCTS, one example

- Address: http://127.0.0.1:8773/beam-search-and-mcts.html
- What it's for: The first step-by-step page, with one fixed question.
- Folder: docs

```bash
python3 -m http.server 8773 --bind 127.0.0.1 --directory /Users/dc/dealroom/docs
```

## Other projects

### United sites

- Address: http://127.0.0.1:8540
- What it's for: The start page of the united project.
- Folder: /Users/dc/united/start_page

```bash
python3 /Users/dc/united/start_page/server.py
```

## Stopping a site

Press Ctrl+C in its Terminal window, or run this with the site's port:

```bash
kill $(lsof -ti tcp:PORT -sTCP:LISTEN)
```
