#!/bin/sh
# Download only the Allgreen agent and run its installer.
# The control plane (Compose, Postgres, web) is not installed here.
set -eu

REPO="${ALLGREEN_AGENT_REPO:-itskovichanton/allgreen}"
REF="${ALLGREEN_AGENT_REF:-master}"

if [ -t 1 ]; then
  bold=$(printf '\033[1m')
  dim=$(printf '\033[2m')
  reset=$(printf '\033[0m')
else
  bold=""
  dim=""
  reset=""
fi

note() {
  printf '  %s\n' "$1"
}

printf '\n%sAllgreen%s\n' "$bold" "$reset"
printf '%sAgent download%s\n' "$dim" "$reset"
printf '\n'
printf 'This downloads the machine agent and starts its installer.\n'
printf 'The platform itself is not installed on this machine.\n'
printf '\n'

if [ "$(id -u)" -ne 0 ]; then
  note "Run it as root: sudo ALLGREEN_PASSWORD=... bash -c \"\$(curl -fsSL <url>)\""
  exit 1
fi

here=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
if [ -f "$here/install.sh" ] && [ -d "$here/scripts" ]; then
  exec "$here/install.sh"
fi

if ! command -v curl >/dev/null 2>&1; then
  note "curl is required to download the agent."
  exit 1
fi

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

checksum_ok() {
  name=$1
  expected=$(awk -v n="$name" '$2 == n { print $1 }' "$tmp/checksums.txt")
  if [ -z "$expected" ]; then
    note "The release has no checksum for $name."
    return 1
  fi
  if command -v sha256sum >/dev/null 2>&1; then
    actual=$(sha256sum "$tmp/$name" | awk '{ print $1 }')
  elif command -v shasum >/dev/null 2>&1; then
    actual=$(shasum -a 256 "$tmp/$name" | awk '{ print $1 }')
  else
    note "sha256sum is required to check the download."
    return 1
  fi
  if [ "$actual" != "$expected" ]; then
    note "The download checksum did not match. The agent was not installed."
    return 1
  fi
}

from_release() {
  tag_url=$(curl -fsSL -o /dev/null -w '%{url_effective}' "https://github.com/${REPO}/releases/latest") || return 1
  tag=${tag_url##*/}
  case $tag in
    ""|*"/"*) return 1 ;;
  esac
  base="https://github.com/${REPO}/releases/download/${tag}"
  curl -fsSL "$base/allgreen-agent.tar.gz" -o "$tmp/allgreen-agent.tar.gz" || return 1
  curl -fsSL "$base/checksums.txt" -o "$tmp/checksums.txt" || return 1
  checksum_ok allgreen-agent.tar.gz || return 1
  mkdir -p "$tmp/agent"
  tar -xzf "$tmp/allgreen-agent.tar.gz" -C "$tmp/agent"
  [ -f "$tmp/agent/install.sh" ] || return 1
  note "Downloaded the agent archive from release $tag."
  exec "$tmp/agent/install.sh"
}

from_git() {
  if ! command -v git >/dev/null 2>&1; then
    note "git is not installed, and the release archive is not published yet."
    note "Install git, or publish the agent release (agent/pack.sh)."
    exit 1
  fi
  note "No agent archive on the latest release. Fetching only agent/ from $REF."
  git clone --depth 1 --filter=blob:none --sparse --branch "$REF" \
    "https://github.com/${REPO}.git" "$tmp/src"
  git -C "$tmp/src" sparse-checkout set agent
  [ -f "$tmp/src/agent/install.sh" ] || {
    note "agent/install.sh is not on branch $REF."
    exit 1
  }
  exec "$tmp/src/agent/install.sh"
}

if ! from_release; then
  from_git
fi
