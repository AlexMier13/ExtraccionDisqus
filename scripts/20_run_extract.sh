#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

mkdir -p runs/logs
LOG="runs/logs/pipeline_$(date +%F_%H%M%S).log"

echo "[INFO] Running pipeline. Log -> $LOG"
sudo docker compose run --rm pipeline 2>&1 | tee "$LOG"
