#!/bin/sh
# Build the agent archive published on a GitHub release.
# The target machine downloads this instead of the whole repository.
set -eu

root=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
out=${1:-"$root/../dist/agent"}
mkdir -p "$out"

tar -C "$root" -czf "$out/allgreen-agent.tar.gz" install.sh start.sh scripts
if command -v sha256sum >/dev/null 2>&1; then
  sha256sum "$out/allgreen-agent.tar.gz" | awk '{ print $1 "  allgreen-agent.tar.gz" }' > "$out/checksums.txt"
elif command -v shasum >/dev/null 2>&1; then
  shasum -a 256 "$out/allgreen-agent.tar.gz" | awk '{ print $1 "  allgreen-agent.tar.gz" }' > "$out/checksums.txt"
else
  echo "sha256sum or shasum is required." >&2
  exit 1
fi

printf 'Wrote %s\n' "$out/allgreen-agent.tar.gz"
printf 'Wrote %s\n' "$out/checksums.txt"
printf 'Upload both files, plus agent/install-agent.sh, to a GitHub release.\n'
