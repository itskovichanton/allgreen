#!/bin/sh
# Publish only the web image as linux/amd64. Run this on the Mac, from anywhere.
# Does not build serviceapi, adminapi, or alerts, and does not run migrations.
set -eu
cd "$(dirname "$0")/.."

if ! docker compose version >/dev/null 2>&1; then
  echo "Install Docker with the Compose plugin, then run this again." >&2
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
  exit 1
fi

export SOURCE_REV="$(date +%s)"
if ! docker buildx inspect allgreen-builder >/dev/null 2>&1; then
  docker buildx create --name allgreen-builder --driver docker-container --use
fi
docker buildx use allgreen-builder

echo "Building monako9255/allgreen-web:latest for linux/amd64 (rev ${SOURCE_REV})."
docker compose \
  -f docker-compose.yml \
  -f docker-compose.build.yml \
  -f docker-compose.publish.amd64.yml \
  build web
docker compose \
  -f docker-compose.yml \
  -f docker-compose.build.yml \
  -f docker-compose.publish.amd64.yml \
  push web
echo "Pushed monako9255/allgreen-web:latest."
echo "On the stand, in the installer directory: sh update-web.sh"
