#!/bin/bash

LAST_HOURS="$1"
NAME="$2"

ROOT="$(cd "$(dirname "$0")" && pwd)"
python3 "$ROOT/analyze_syslog.py" \
  --last-hours "$LAST_HOURS" \
  --name "$NAME" \
  --json-output \
  --use_log_files 1