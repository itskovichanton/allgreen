#!/bin/zsh
# Stop what deploy/dev.sh and deploy/dev-ui.sh start on this Mac, then stop
# the Docker services those scripts bring up. Volumes stay.
set -u
cd "$(dirname "$0")/.."
root=$PWD

ask_stop() {
  local pid=$1
  kill -INT "$pid" 2>/dev/null || kill "$pid" 2>/dev/null || true
}

for pid in ${(f)"$(pgrep -f 'deploy/dev(-ui)?\.sh' 2>/dev/null || true)"}; do
  [[ -n "$pid" ]] || continue
  ask_stop "$pid"
done

sleep 1

belongs_here() {
  local pid=$1
  local cmd cwd
  cmd=$(ps -p "$pid" -o command= 2>/dev/null || true)
  cwd=$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -n 1)
  [[ "$cmd" == *"$root"* || "$cwd" == "$root"* ]]
}

stop_listeners() {
  local port=$1 signal=$2
  local pid
  for pid in ${(f)"$(lsof -nP -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)"}; do
    [[ -n "$pid" ]] || continue
    belongs_here "$pid" || continue
    kill "$signal" "$pid" 2>/dev/null || true
  done
}

for port in 3000 8081 8082 8084; do
  stop_listeners "$port" -TERM
done
sleep 1
for port in 3000 8081 8082 8084; do
  stop_listeners "$port" -KILL
done

docker compose stop postgres redis minio migrate glitchtip-db glitchtip >/dev/null 2>&1 || true
echo "Dev stack stopped."
