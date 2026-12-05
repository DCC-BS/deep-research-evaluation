#!/usr/bin/env bash
# bebbi-deep-research: two checkouts side by side (bebbi-dr = ../bebbi-deep-research, bebbi-dr@review = the variant's
# path) on the German set and the 20 DRB tasks, then judged.
set -uo pipefail
cd "$(dirname "$0")/.."
ALL="51 53 57 59 66 68 69 71 72 77 78 81 82 87 90 93 94 96 97 100"
CANDS="${CANDS:-bebbi-dr bebbi-dr@review}"
log() { echo "=== $(date -Is) $*"; }

# Unless the stack is up already, wait until no other process holds GPU memory.
if ! docker compose ps --status running --services | grep -qx vllm-gemma; then
  until [ -z "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader)" ]; do sleep 300; done
fi
log "starting the stack"
docker compose --profile llm --profile search up -d --wait || { log "stack failed"; exit 1; }

for cand in $CANDS; do log "de $cand"; uv run python -m eval.run --candidate "$cand" --set de --concurrency 1; done
for cand in $CANDS; do log "drb $cand"; uv run python -m eval.run --candidate "$cand" --set drb --ids $ALL --concurrency 1; done
for cand in $CANDS; do
  log "judge $cand"
  uv run python -m eval.judge_de --candidate "$cand"
  uv run python -m eval.judge_drb --candidate "$cand" --ids $ALL
done
uv run python -m eval.report --ids $ALL | tee results/bebbi-dr-report.md
log "done"
