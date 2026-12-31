had claude add crosslinks to excel .xslx

## Prerequisites

- Python 3. Most servers use only the standard library. The search, review and hill climber apps need the packages in `requirements.txt`:

  ```bash
  python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
  ```

- Node.js 18 or newer, with `npm` on your `PATH`

Run every command below from the repository root (the folder that contains this README).

## 1. Dealroom Unified Workbench (.docx/.pptx BM25 + 5 .xlsx strategies + live MCP)

Frontend URL: http://127.0.0.1:8769

Start the Python server (serves the API and the built React UI):

```bash
python3 tools/xlsx_workbench_server.py --port 8769
```

Rebuild the React UI after editing `tools/xlsx_workbench_ui/src/`:

```bash
npm --prefix tools/xlsx_workbench_ui install
npm --prefix tools/xlsx_workbench_ui run build
```

Optional Vite dev server with hot reload (also needs the Python server above):

```bash
npm --prefix tools/xlsx_workbench_ui run dev
```

## 2. Standalone .docx/.pptx BM25 search UI

Frontend URL: http://127.0.0.1:8768

Start the Python server (serves the API and the built React UI):

```bash
python3 tools/bm25_server.py --port 8768
```

Rebuild the React UI after editing `tools/bm25_ui/src/`:

```bash
npm --prefix tools/bm25_ui install
npm --prefix tools/bm25_ui run build
```

Optional Vite dev server with hot reload (also needs the Python server above):

```bash
npm --prefix tools/bm25_ui run dev
```

If a port is already in use, find what holds it with `lsof -iTCP:8768 -sTCP:LISTEN` and stop that process, or the server will fail with `Address already in use`.
