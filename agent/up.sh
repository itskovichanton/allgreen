#!/bin/sh
# Run the agent in a container. Nothing is installed on the Mac.
# The container can see Docker containers through the Docker socket.
set -eu
cd "$(dirname "$0")"
ROOT=$(pwd)
REPO=$(cd "$ROOT/.." && pwd)
NAME=allgreen-agent
PORT="${ALLGREEN_AGENT_PORT:-4001}"
AGENT_USER="${ALLGREEN_AGENT_USER:-agent}"

password=${ALLGREEN_AGENT_PASSWORD:-}
if [ -z "$password" ] && [ -f "$REPO/.env" ]; then
  password=$(grep -E '^ALLGREEN_PASSWORD=' "$REPO/.env" | head -1 | cut -d= -f2- | tr -d '"')
fi
if [ -z "$password" ]; then
  echo "Set ALLGREEN_PASSWORD in .env or ALLGREEN_AGENT_PASSWORD." >&2
  exit 1
fi

case "$(uname -m)" in
  arm64|aarch64) darch=aarch64; sarch=arm64 ;;
  x86_64|amd64) darch=x86_64; sarch=amd64 ;;
  *) echo "Unsupported CPU: $(uname -m)" >&2; exit 1 ;;
esac

cache="$REPO/.build/agent-bin"
mkdir -p "$cache"
if [ ! -x "$cache/docker" ]; then
  if [ -x "$REPO/.build/docker-cli/$darch/docker" ]; then
    cp "$REPO/.build/docker-cli/$darch/docker" "$cache/docker"
  else
    curl -fsSL "https://download.docker.com/linux/static/stable/$darch/docker-27.5.1.tgz" \
      | tar -xz -C /tmp docker/docker
    mv /tmp/docker/docker "$cache/docker"
  fi
  chmod +x "$cache/docker"
fi
if [ ! -x "$cache/shell2http" ]; then
  tag_url=$(curl -fsSL -o /dev/null -w '%{url_effective}' https://github.com/msoap/shell2http/releases/latest)
  tag=${tag_url##*/}
  ver=${tag#v}
  name="shell2http_${ver}_linux_${sarch}.tar.gz"
  base="https://github.com/msoap/shell2http/releases/download/${tag}"
  tmp=$(mktemp -d)
  curl -fsSL "$base/$name" -o "$tmp/$name"
  curl -fsSL "$base/checksums.txt" -o "$tmp/checksums.txt"
  expected=$(awk -v n="$name" '$2 == n { print $1 }' "$tmp/checksums.txt")
  actual=$(shasum -a 256 "$tmp/$name" | awk '{ print $1 }')
  if [ -z "$expected" ] || [ "$actual" != "$expected" ]; then
    echo "shell2http checksum did not match." >&2
    rm -rf "$tmp"
    exit 1
  fi
  tar -xzf "$tmp/$name" -C "$tmp"
  mv "$tmp/shell2http" "$cache/shell2http"
  chmod +x "$cache/shell2http"
  rm -rf "$tmp"
fi

docker build -t allgreen-agent:local -f - "$cache" <<'EOF'
FROM python:3.12-slim-bookworm
RUN apt-get update \
    && apt-get install -y --no-install-recommends bash procps iproute2 jq bc \
    && rm -rf /var/lib/apt/lists/*
COPY shell2http /usr/local/bin/shell2http
COPY docker /usr/local/bin/docker
RUN chmod +x /usr/local/bin/shell2http /usr/local/bin/docker
EOF

docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d --name "$NAME" \
  -p "${PORT}:${PORT}" \
  -v "$ROOT:/opt/allgreen-agent:ro" \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -e ALLGREEN_AGENT_USER="$AGENT_USER" \
  -e ALLGREEN_AGENT_PASSWORD="$password" \
  -e ALLGREEN_AGENT_PORT="$PORT" \
  allgreen-agent:local \
  bash /opt/allgreen-agent/start.sh >/dev/null

echo "Agent container ${NAME} is up on http://127.0.0.1:${PORT}"
echo "Stop it with ./down.sh. It is not installed on the Mac."
