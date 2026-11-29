#!/bin/bash

LAST_HOURS="$1"
NAME="$2"

python /opt/allgreen-agent/scripts/analyze_syslog.py \
  --last-hours "$LAST_HOURS" \
  --name "$NAME" \
  --json-output \
  --use_log_files 1