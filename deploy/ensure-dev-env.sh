#!/bin/bash
# Demo secrets for make dev. A non-empty value already in .env stays.
set -euo pipefail
cd "$(dirname "$0")/.."

wrote=0
fill() {
  local key=$1 value=$2
  touch .env
  if awk -F= -v k="$key" '$1==k && length(substr($0, index($0, "=")+1))>0 { found=1 } END { exit !found }' .env; then
    return
  fi
  local tmp
  tmp=$(mktemp)
  awk -F= -v k="$key" -v v="$value" '
    $1==k { print k "=" v; seen=1; next }
    { print }
    END { if (!seen) print k "=" v }
  ' .env > "$tmp"
  mv "$tmp" .env
  wrote=1
}

fill ALLGREEN_PASSWORD allgreen
fill ALLGREEN_ADMIN_PIN 12345
fill JWT_SECRET allgreen
fill GLITCHTIP_SECRET_KEY allgreen

if [[ "$wrote" -eq 1 ]]; then
  echo "Filled empty dev secrets in .env (password allgreen, admin PIN 12345)."
fi
