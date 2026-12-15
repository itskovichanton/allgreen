#!/bin/bash
# Local UI. Backend stays in Compose. Nuxt runs on this machine so edits apply
# without an image rebuild. The proxy must use the published ports: inside
# the web image those names are serviceapi and adminapi.
set -euo pipefail
cd "$(dirname "$0")/.."
bash deploy/ensure-dev-env.sh

export SERVICEAPI_INTERNAL_URL="${SERVICEAPI_INTERNAL_URL:-http://127.0.0.1:8081}"
export ADMINAPI_INTERNAL_URL="${ADMINAPI_INTERNAL_URL:-http://127.0.0.1:8082}"
export NUXT_PUBLIC_SERVICE_API_URL="${NUXT_PUBLIC_SERVICE_API_URL:-http://127.0.0.1:8081}"
export NUXT_PUBLIC_ADMIN_API_URL="${NUXT_PUBLIC_ADMIN_API_URL:-http://127.0.0.1:8082}"
export NUXT_PUBLIC_SENTRY_URL="${NUXT_PUBLIC_SENTRY_URL:-http://127.0.0.1:8000}"

# Python APIs run on the Mac. Compose keeps only the data services.
docker compose stop web serviceapi adminapi alerts >/dev/null 2>&1 || true
docker compose rm -f web serviceapi adminapi alerts >/dev/null 2>&1 || true
docker compose up -d postgres redis minio glitchtip-db glitchtip

cd web
if [[ ! -d node_modules ]]; then
  npm install
fi
exec npm run dev -- --host 0.0.0.0 --port 3000
