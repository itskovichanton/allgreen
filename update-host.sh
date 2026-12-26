#!/bin/sh
# Update a machine that already has Allgreen installed.
# Pulls the four app images and applies migrations 003 and 004.
# Leaves Postgres, Redis, RabbitMQ, and GlitchTip running.
set -eu

if [ -t 1 ]; then
  bold=$(printf '\033[1m')
  green=$(printf '\033[32m')
  dim=$(printf '\033[2m')
  reset=$(printf '\033[0m')
else
  bold=""
  green=""
  dim=""
  reset=""
fi

step_n=0
step() {
  step_n=$((step_n + 1))
  printf '\n%sStep %s%s  %s\n' "$bold" "$step_n" "$reset" "$1"
}
note() {
  printf '  %s\n' "$1"
}
good() {
  printf '  %s%s%s\n' "$green" "$1" "$reset"
}

if [ -n "${1:-}" ]; then
  cd "$1"
fi
if [ ! -f docker-compose.yml ] || [ ! -f .env ]; then
  echo "Run this in the Allgreen directory, the one that contains .env." >&2
  echo "Example: sh update-host.sh /home/aitskovich/allgreen" >&2
  exit 1
fi
if ! docker compose version >/dev/null 2>&1; then
  echo "Docker Compose plugin is required. The old docker-compose command is not enough." >&2
  exit 1
fi

printf '\n%sAllgreen%s\n' "$bold" "$reset"
printf '%sUpdate an existing install%s\n' "$dim" "$reset"
printf '\n'
note "Directory: $(pwd)"

step "Teach the existing Compose file about the new migrations"
cp docker-compose.yml docker-compose.yml.bak
add_migration() {
  file=$1
  db=${2:-allgreen_admin}
  if grep -q "$file" docker-compose.yml; then
    note "$file is already listed."
    return
  fi
  awk -v file="$file" -v db="$db" '
    $0 == "  minio:" && !done {
      print "        psql -h \"$$PGHOST\" -p \"$$PGPORT\" -U \"$$PGUSER\" -d " db " -v ON_ERROR_STOP=1 \\"
      print "          -f /opt/allgreen/deploy/postgres/migrations/" file
      print ""
      done = 1
    }
    { print }
  ' docker-compose.yml > docker-compose.yml.new
  mv docker-compose.yml.new docker-compose.yml
  if ! grep -q "$file" docker-compose.yml; then
    echo "Could not add $file. The serviceapi service was not found where expected." >&2
    exit 1
  fi
  good "Added $file."
}
add_migration 003_allgreen_admin.sql
add_migration 004_system_settings.sql
add_migration 005_allgreen.sql allgreen
add_migration 005_allgreen_admin.sql
add_migration 006_allgreen_admin.sql
add_migration 007_allgreen_admin.sql
add_migration 008_allgreen_admin.sql
add_migration 009_allgreen_admin.sql
add_migration 010_allgreen_admin.sql
add_migration 011_allgreen_admin.sql
add_migration 012_allgreen.sql allgreen
add_migration 013_allgreen.sql allgreen
add_migration 014_allgreen.sql allgreen
add_migration 015_allgreen.sql allgreen
add_migration 016_allgreen.sql allgreen
add_migration 018_allgreen.sql allgreen
add_migration 017_allgreen_admin.sql
add_migration 019_allgreen_admin.sql
add_migration 020_allgreen.sql allgreen
add_migration 021_allgreen.sql allgreen
add_migration 022_allgreen.sql allgreen
add_migration 020_allgreen_admin.sql
add_migration 021_allgreen_admin.sql
add_migration 022_allgreen_admin.sql
add_migration 023_allgreen_admin.sql
add_migration 024_allgreen_admin.sql
if grep -q 'EMAIL_URL: consolemail://$' docker-compose.yml; then
  awk '{gsub(/EMAIL_URL: consolemail:\/\//, "EMAIL_URL: ${GLITCHTIP_EMAIL_URL:-consolemail://}")} {print}' \
    docker-compose.yml > docker-compose.yml.new
  mv docker-compose.yml.new docker-compose.yml
  good "GlitchTip will read GLITCHTIP_EMAIL_URL from .env."
else
  note "GlitchTip email setting is already configurable."
fi

step "Pull the four new images"
note "Postgres, Redis, RabbitMQ, and GlitchTip stay as they are."
docker compose pull serviceapi adminapi alerts web
if ! docker run --rm --entrypoint sh monako9255/allgreen-serviceapi:latest \
  -c 'test -f /opt/allgreen/deploy/postgres/migrations/004_system_settings.sql'; then
  echo "The serviceapi image on Docker Hub does not contain the new migrations yet." >&2
  echo "On the Mac, run ./dockerhub.publish.amd64.sh, then run this script again." >&2
  exit 1
fi

step "Run migrations and restart the app"
if ! docker compose up -d migrate serviceapi adminapi alerts web; then
  echo "Migration failed. Last lines from allgreen-migrate-1:" >&2
  docker logs allgreen-migrate-1 2>&1 | tail -40 >&2 || true
  exit 1
fi
good "Service API is on port 8081, admin API on 8082, alerts on 8084, web on 3000."
note "Open Settings, save SMTP, then put the shown address into GLITCHTIP_EMAIL_URL in .env."
note "After that, run: docker compose up -d glitchtip"
