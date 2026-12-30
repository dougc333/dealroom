#!/usr/bin/env bash
# Bring up (or update) the local kind cluster with one command.
#   scripts/kind-up.sh            # cluster, images, Secret, manifests, API
#   scripts/kind-up.sh --reload   # the same, and run the ingestion Job again
# Safe to rerun: after changing .env or the code, run it again and the
# cluster gets the new Secret and the new images. A finished Job does not run
# again on its own; --reload is for a change in the ingestion or load code.
# A finished Job cannot be edited either: after changing k8s/ingest-job.yaml
# use --reload, and after changing the mongodb-init Job in k8s/mongodb.yaml
# run "kubectl delete job mongodb-init" first (it is safe to run again).
set -euo pipefail

RELOAD=false
case "${1:-}" in
  "") ;;
  --reload) RELOAD=true ;;
  *) echo "usage: scripts/kind-up.sh [--reload]" >&2; exit 2 ;;
esac

CLUSTER=contract-graphrag
IMAGE=contract-graphrag:latest                      # the API
INGESTION_IMAGE=contract-graphrag-ingestion:latest  # the ingestion Job
# Always talk to the kind cluster, never to another one kubectl may point at.
KUBECTL=(kubectl --context "kind-$CLUSTER")

# Run from the repository root: kind-config.yaml mounts ./data from here.
cd "$(dirname "$0")/.."
[ -f .env ] || { echo ".env not found: copy .env.example and fill it in" >&2; exit 1; }

# Wait until the ingestion Job completes, and stop at once if it failed
# (kubectl wait only watches one condition, so it would wait the full time).
wait_for_ingest() {
  for _ in $(seq 180); do   # 180 x 5 s = 15 minutes
    conditions=$("${KUBECTL[@]}" get job ingest -o jsonpath='{.status.conditions[?(@.status=="True")].type}')
    case "$conditions" in
      *Failed*) echo "the ingestion Job failed: kubectl --context kind-$CLUSTER logs job/ingest" >&2; exit 1 ;;
      *Complete*) echo "ingestion Job complete"; return 0 ;;
    esac
    sleep 5
  done
  echo "the ingestion Job did not finish in 15 minutes" >&2; exit 1
}

# 1. The cluster, only if it does not exist yet.
if ! kind get clusters | grep -qx "$CLUSTER"; then
  kind create cluster --name "$CLUSTER" --config infra/kind-config.yaml
fi

# 2. Our two images: built here (cached layers make a rebuild fast) and
#    copied into the node, because they are not in any registry.
docker build -t "$IMAGE" .
docker build --target ingestion -t "$INGESTION_IMAGE" .
kind load docker-image "$IMAGE" "$INGESTION_IMAGE" --name "$CLUSTER"

# 3. The Secret, from .env. "create --dry-run | apply" writes it whether it
#    exists or not, so a changed key replaces the old one.
"${KUBECTL[@]}" create secret generic contract-graphrag-secrets \
  --from-env-file=.env --dry-run=client -o yaml | "${KUBECTL[@]}" apply -f -

# 4. Every service and the ingestion Job. With --reload, the old Job is
#    deleted first, and its pod with it (foreground), so that two ingestion
#    pods never write to OpenArch at the same time.
if $RELOAD; then
  "${KUBECTL[@]}" delete job ingest --ignore-not-found --cascade=foreground
fi
"${KUBECTL[@]}" apply -f k8s/

# 5. Restart the API so it reads the current Secret and image, then wait.
"${KUBECTL[@]}" rollout restart deployment/api
"${KUBECTL[@]}" rollout status deployment/api --timeout=10m
wait_for_ingest


echo
echo "Ready. To call the API:"
echo "  kubectl --context kind-$CLUSTER port-forward svc/api 8000:8000"
