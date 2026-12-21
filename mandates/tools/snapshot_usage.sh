#!/usr/bin/env bash
# Capture a timestamped Antigravity quota snapshot for FACTORY.md evidence.
# Usage: ./mandates/tools/snapshot_usage.sh <seat-name> <label> [out-dir]
set -euo pipefail

SEAT="${1:?Usage: snapshot_usage.sh <seat-name> <label> [out-dir]}"
LABEL="${2:?Usage: snapshot_usage.sh <seat-name> <label> [out-dir]}"
OUT_DIR="${3:-./usage-snapshots}"

mkdir -p "$OUT_DIR"
TS="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${OUT_DIR}/${TS}_${SEAT}_${LABEL}.json"

if ! command -v agy >/dev/null 2>&1; then
  echo "error: agy not found in PATH" >&2
  exit 1
fi

agy usage --json > "$OUT_FILE"
echo "saved: $OUT_FILE"
