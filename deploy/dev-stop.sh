#!/bin/bash
# Stop the local Allgreen dev stack: Nuxt, serviceapi, adminapi, alerts, and
# the Docker services those processes use. Database volumes stay.
set -u
cd "$(dirname "$0")/.."
root=$PWD

cwd_of() {
  lsof -a -p "$1" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -n 1
}

belongs_here() {
  local pid=$1 cwd cmd
  cwd=$(cwd_of "$pid")
  cmd=$(ps -p "$pid" -o command= 2>/dev/null || true)
  case "$cwd" in
    "$root"|"$root"/*) return 0 ;;
  esac
  case "$cmd" in
    *"$root"/*) return 0 ;;
  esac
  return 1
}

is_dev_process() {
  local cmd=$1
  case "$cmd" in
    *main.py*|*nuxt*|*npm\ run\ dev*|*deploy/dev.sh*|*deploy/dev-ui.sh*|*node_modules/.bin/nuxt*|*@nuxt/cli*)
      return 0
      ;;
  esac
  return 1
}

stop_pid() {
  local pid=$1 signal=$2
  kill -0 "$pid" 2>/dev/null || return 0
  belongs_here "$pid" || return 0
  kill "$signal" "$pid" 2>/dev/null || true
}

stop_dev_processes() {
  local signal=$1 pid cmd
  for pid in $(ps -ax -o pid=); do
    cmd=$(ps -p "$pid" -o command= 2>/dev/null || true)
    is_dev_process "$cmd" || continue
    stop_pid "$pid" "$signal"
  done
}

stop_listeners() {
  local port=$1 signal=$2 pid
  for pid in $(lsof -nP -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true); do
    stop_pid "$pid" "$signal"
  done
}

stop_dev_processes -TERM
for port in 3000 8081 8082 8084; do
  stop_listeners "$port" -TERM
done

sleep 1

stop_dev_processes -KILL
for port in 3000 8081 8082 8084; do
  stop_listeners "$port" -KILL
done

docker compose stop postgres redis minio migrate glitchtip glitchtip-db rabbitmq >/dev/null 2>&1 || true
echo "Dev stack stopped."
