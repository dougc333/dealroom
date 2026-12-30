# Two images from one file:
#   docker build -t contract-graphrag .                                   # the API (last stage, the default)
#   docker build --target ingestion -t contract-graphrag-ingestion .     # the ingestion Job
# The API image leaves out the "ingestion" dependency group (pyproject.toml),
# which only the ingestion side imports.

# --- Shared base of both build stages: uv and the lock file ---
FROM python:3.12-slim AS uv
COPY --from=ghcr.io/astral-sh/uv:0.12.24 /uv /bin/uv
WORKDIR /app
# Compile to bytecode now (faster start); copy files instead of linking, since
# the cache is not kept; use the image's Python, never download another.
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./

# --- Build stage of the API: its locked dependencies and our package ---
FROM uv AS build
# Dependencies first, in their own layer: it is rebuilt only when the lock
# file changes, not on every code change. --no-default-groups: neither the dev
# tools nor the ingestion group.
RUN uv sync --frozen --no-default-groups --no-install-project
# Then our package, installed as a normal (not editable) package, so the
# final stage needs the virtual environment only.
COPY README.md ./
COPY src ./src
RUN uv sync --frozen --no-default-groups --no-editable

# --- Build stage of the Job: the same, plus the ingestion group ---
FROM uv AS build-ingestion
# The group in the dependency layer too, so a code change does not install
# pyarrow and liteparse again.
RUN uv sync --frozen --no-default-groups --group ingestion --no-install-project
COPY README.md ./
COPY src ./src
RUN uv sync --frozen --no-default-groups --group ingestion --no-editable

# --- Shared base of both images: Python and a non-root user ---
FROM python:3.12-slim AS runtime
RUN useradd --create-home --uid 10001 app
WORKDIR /app
# Logs go out at once (kubectl logs), not held in a buffer.
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1

# --- The ingestion Job's image (k8s/ingest-job.yaml) ---
FROM runtime AS ingestion
COPY --from=build-ingestion --chown=app:app /app/.venv /app/.venv
USER app
CMD ["python", "-m", "contract_graphrag.ingestion.pipeline"]

# --- The API's image: last, so a plain `docker build .` gives it ---
FROM runtime AS api
COPY --from=build --chown=app:app /app/.venv /app/.venv
USER app
EXPOSE 8000
CMD ["uvicorn", "contract_graphrag.main:app", "--host", "0.0.0.0", "--port", "8000"]
