#!/bin/zsh
# Infra in Docker. serviceapi, adminapi, alerts, and Nuxt run on this Mac.
# Ctrl+C stops the three Python services and the dev server.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD

python="${PYTHON:-/Library/Frameworks/Python.framework/Versions/3.12/bin/python3}"
sdk="${SDK:-$root/../allgreen-sdk}"

export SERVICEAPI_INTERNAL_URL="${SERVICEAPI_INTERNAL_URL:-http://127.0.0.1:8081}"
export ADMINAPI_INTERNAL_URL="${ADMINAPI_INTERNAL_URL:-http://127.0.0.1:8082}"
export NUXT_PUBLIC_SERVICE_API_URL="${NUXT_PUBLIC_SERVICE_API_URL:-http://127.0.0.1:8081}"
export NUXT_PUBLIC_ADMIN_API_URL="${NUXT_PUBLIC_ADMIN_API_URL:-http://127.0.0.1:8082}"
export NUXT_PUBLIC_SENTRY_URL="${NUXT_PUBLIC_SENTRY_URL:-http://127.0.0.1:8000}"

if [[ -d "$sdk/src/allgreen" ]]; then
  export PYTHONPATH="$sdk${PYTHONPATH:+:$PYTHONPATH}"
fi

docker compose stop web serviceapi adminapi alerts >/dev/null 2>&1 || true
docker compose rm -f web serviceapi adminapi alerts >/dev/null 2>&1 || true
docker compose up -d postgres redis minio migrate glitchtip-db glitchtip
# compose wait only sees running containers. Migrate often exits before that
# list is taken, which makes a successful run look like "no containers".
migrate_id=$(docker compose ps -aq migrate | head -n 1)
if [[ -z "$migrate_id" ]]; then
  echo "Migrate container was not created." >&2
  exit 1
fi
migrate_code=$(docker wait "$migrate_id")
if [[ "$migrate_code" != "0" ]]; then
  docker compose logs migrate >&2 || true
  echo "Database migration failed (exit $migrate_code)." >&2
  exit 1
fi

pids=()
cleanup() {
  local pid
  for pid in "${pids[@]}"; do
    kill "$pid" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

for svc in serviceapi adminapi alerts; do
  (cd "$root/$svc" && exec "$python" main.py) &
  pids+=($!)
done
sleep 1
for pid in "${pids[@]}"; do
  if ! kill -0 "$pid" 2>/dev/null; then
    echo "A service exited during startup. Logs are above." >&2
    exit 1
  fi
done

cd "$root/web"
if [[ ! -d node_modules ]]; then
  npm install
fi
npm run dev -- --host 0.0.0.0 --port 3000
