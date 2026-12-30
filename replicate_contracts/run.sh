#!/bin/bash
# ./run.sh free    Docker, data, search index. Costs nothing. 15 to 40 minutes, mostly downloads
# ./run.sh try     DeepSeek reads one contract. A few cents at most
# ./run.sh build   DeepSeek reads all 30 contracts, then the graph is loaded
# ./run.sh ask     40 questions to both systems, then the report
# ./run.sh stop    turns the databases off. Nothing is deleted
# All paid steps together stop at $1. Another limit: LIMIT=0.5 ./run.sh build. A second, independent run of the questions: RUN=2 ./run.sh ask
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; P="$HERE/project"; export RESULTS="$HERE/results" PORT="${PORT:-8899}"; mkdir -p "$RESULTS"
export OPENAI_BASE_URL="http://127.0.0.1:$PORT/v1" OPENAI_API_KEY=local LANGSMITH_TRACING=false OPENARCH_URL=http://localhost:18080 NEO4J_URI=bolt://localhost:17687 TOKENIZERS_PARALLELISM=false
say() { printf '\n== %s\n' "$*"; }
die() { printf '\n%s\n' "$*" >&2; exit 1; }
STEP="${1:-}"
case "$STEP" in free|try|build|ask|stop) ;; *) sed -n '2,7p' "$0" | sed 's/^# //'; exit 1;; esac
command -v uv >/dev/null || die "uv is missing: https://docs.astral.sh/uv/"
if [ -z "${NO_DOCKER:-}" ]; then
  command -v docker >/dev/null || die "Docker is missing."
  docker info >/dev/null 2>&1 || die "Docker isn't running. Open Docker Desktop, wait until it says it's running, then start this again."
fi
FILES=(-f "$P/infra/docker-compose.yml" -f "$HERE/ports.yml"); [ -f "$RESULTS/amd64.yml" ] && FILES+=(-f "$RESULTS/amd64.yml")
dc() { docker compose -p contracts "${FILES[@]}" --env-file "$P/.env" "$@"; }

if [ ! -f "$P/.env" ]; then
  pw="$(uuidgen 2>/dev/null || cat /proc/sys/kernel/random/uuid)"
  printf 'OPENAI_API_KEY=local\nEMBEDDING_MODEL=qwen3-embedding-0.6b\nEMBEDDING_DIMENSIONS=1024\nLLM_MODEL=deepseek-v4-flash-0731\nOPENARCH_URL=http://localhost:8080\nOPENARCH_USER=admin\nOPENARCH_PASSWORD=password\nNEO4J_URI=bolt://localhost:7687\nNEO4J_USER=neo4j\nNEO4J_PASSWORD=%s\nPOSTGRES_PASSWORD=%s\nAGENT_RECURSION_LIMIT=12\nAGENT_TIMEOUT_S=300\n' "$pw" "$pw" > "$P/.env"
fi
if [ "$STEP" = stop ]; then dc stop; exit; fi
case "$STEP" in try|build|ask) [ -n "${HYPERBOLIC_API_KEY:-}" ] || die "HYPERBOLIC_API_KEY is not set in this shell. Run: source ~/.zshrc";; esac

bridge() {
  curl -fs "http://127.0.0.1:$PORT/" >/dev/null 2>&1 && die "Port $PORT is in use, maybe by another run of this script. Stop that one, or use another port: PORT=8898 ./run.sh $STEP"
  if [ "${EMBED_MODEL:-}" = test ]; then uv run --no-project --python 3.12 --with jsonschema python "$HERE/bridge.py" > "$RESULTS/bridge.log" 2>&1 &
  else uv run --no-project --python 3.12 --with jsonschema --with 'sentence-transformers>=3' python "$HERE/bridge.py" > "$RESULTS/bridge.log" 2>&1 & fi
  BRIDGE=$!; trap 'kill $BRIDGE 2>/dev/null || true' EXIT
  for _ in $(seq 600); do curl -fs "http://127.0.0.1:$PORT/" >/dev/null 2>&1 && return; kill -0 $BRIDGE 2>/dev/null || die "The bridge didn't start: $(tail -5 "$RESULTS/bridge.log")"; sleep 1; done
  die "The bridge didn't start in 10 minutes."
}

databases() {
  [ -n "${NO_DOCKER:-}" ] && return
  if [ -z "$(dc ps -q neo4j 2>/dev/null)" ]; then
    for port in 18080 17474 17687; do if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then die "Port $port is in use by another program. See which: lsof -i :$port"; fi; done
  fi
  IMAGE=ghcr.io/hyland/openarch-app-jvm:latest
  if ! docker image inspect $IMAGE >/dev/null 2>&1; then
    docker pull $IMAGE || { say "No version for this processor. Taking the Intel one, which is slower."; docker pull --platform linux/amd64 $IMAGE; printf 'services:\n  openarch-app:\n    platform: linux/amd64\n' > "$RESULTS/amd64.yml"; FILES+=(-f "$RESULTS/amd64.yml"); }
  fi
  for try in 1 2 3 4 5 6; do   # a slow connection can break off a download; what is complete is kept
    dc pull --quiet --policy missing openarch-app neo4j mongodb mongodb-init opensearch && break
    [ $try = 6 ] && die "The downloads from Docker keep breaking off. Check the connection and start the same command again."
    say "Download broke off, trying again ($try of 5)"; sleep 10
  done
  dc up -d openarch-app neo4j
  printf 'Waiting for the databases'
  for _ in $(seq 120); do
    if [ "$(curl -s -o /dev/null -w '%{http_code}' -u admin:password http://localhost:18080/swagger-ui/index.html || true)" = 200 ] && curl -fs http://localhost:17474 >/dev/null; then echo " ready"; return; fi
    printf .; sleep 5
  done
  die "The databases didn't answer in 10 minutes. See: docker logs openarch-app"
}

cd "$P"
if [ "$STEP" = free ]; then
  say "1 of 5: the author's program"; uv sync -q
  say "2 of 5: the contracts (106 MB)"
  if [ ! -f data/raw/CUAD_v1/master_clauses.csv ]; then
    mkdir -p data/raw; curl -fL --retry 3 -o data/raw/CUAD_v1.zip "https://zenodo.org/records/4595826/files/CUAD_v1.zip?download=1"
    uv run python - <<'PY'
import hashlib, sys, zipfile
f = "data/raw/CUAD_v1.zip"
if hashlib.md5(open(f, "rb").read()).hexdigest() != "c38f490a984420b8a62600db401fafd5": sys.exit("The download is damaged. Start again.")
zipfile.ZipFile(f).extractall("data/raw")
PY
  fi
  say "3 of 5: cut the contracts into parts"; uv run python scripts/preview_chunks.py --all --save | tail -1
  say "4 of 5: databases"; databases
  say "5 of 5: search index (the first time downloads the embedding model, 1.2 GB)"; bridge; uv run python -m contract_graphrag.ingestion.ingest
  say "Ready. Nothing was paid. Next: ./run.sh try"
fi
if [ "$STEP" = try ]; then
  bridge; say "DeepSeek reads one contract"; uv run python "$HERE/build_graph.py" --only VITAMIN
  say "Now compare that amount with Hyperbolic's usage page. If it fits: ./run.sh build"
fi
if [ "$STEP" = build ]; then
  bridge; say "DeepSeek reads 30 contracts"; uv run python "$HERE/build_graph.py"
  say "Against the lawyers' labels"; uv run python -m contract_graphrag.evaluation.extraction_eval
  cp docs/evaluation/phase-3-extraction.md "$RESULTS/extraction.md"
  say "Load the graph"; databases; uv run python -m contract_graphrag.ingestion.graph.load --reset | tail -4
  say "Next: ./run.sh ask"
fi
if [ "$STEP" = ask ]; then databases; bridge; say "40 questions, twice"; uv run python "$HERE/ask.py"; fi
