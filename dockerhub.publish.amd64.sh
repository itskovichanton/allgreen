#!/bin/sh
# Push serviceapi, adminapi, alerts, and web to Docker Hub as linux/amd64 only.
# Postgres, Redis, RabbitMQ, and GlitchTip are not built or pushed.
set -eu
cd "$(dirname "$0")"

if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  echo "Install Docker with the Compose plugin, then run this again." >&2
  exit 1
fi
if ! command -v make >/dev/null 2>&1; then
  echo "make is required. It copies the local framework into the images." >&2
  exit 1
fi

user=$(docker info 2>/dev/null | awk -F': ' '/^ Username:/ {print $2}')
if [ -z "$user" ] && [ -f "$HOME/.docker/config.json" ]; then
  store=$(sed -n 's/.*"credsStore"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$HOME/.docker/config.json")
  if [ -n "$store" ] && command -v "docker-credential-$store" >/dev/null 2>&1; then
    creds=$(printf '%s' 'https://index.docker.io/v1/' | "docker-credential-$store" get 2>/dev/null || true)
    user=$(printf '%s' "$creds" | sed -n 's/.*"Username"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')
    unset creds
  fi
fi
if [ -z "$user" ]; then
  echo "Docker Hub is not logged in. Run: docker login" >&2
  echo "Use the account that owns the monako9255/allgreen-* repositories." >&2
  exit 1
fi

echo "Publishing Allgreen images as ${user}."
echo "Building serviceapi, adminapi, alerts, and web for linux/amd64 only."
export SOURCE_REV="$(date +%s)"
make framework sdk-wheel
for darch in aarch64 x86_64; do
  if [ ! -x ".build/docker-cli/$darch/docker" ] || [ ! -x ".build/docker-cli/$darch/docker-compose" ]; then
    echo "Docker CLI for $darch was not staged. make framework should download it before the amd64 build." >&2
    exit 1
  fi
done
if ! docker buildx inspect allgreen-builder >/dev/null 2>&1; then
  docker buildx create --name allgreen-builder --driver docker-container --use
fi
docker buildx use allgreen-builder
docker compose \
  -f docker-compose.yml \
  -f docker-compose.build.yml \
  -f docker-compose.publish.amd64.yml \
  build serviceapi adminapi alerts web
docker compose \
  -f docker-compose.yml \
  -f docker-compose.build.yml \
  -f docker-compose.publish.amd64.yml \
  push serviceapi adminapi alerts web
echo "Pushed linux/amd64 :latest for serviceapi, adminapi, alerts, and web."
echo "On the server, copy update-host.sh into the Allgreen directory and run: sh update-host.sh"
