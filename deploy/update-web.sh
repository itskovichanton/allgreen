#!/bin/sh
# Replace only the web container. Run this on the stand, in the installer
# directory that contains docker-compose.yml.
# Does not pull the other images, does not run migrate, and does not touch volumes.
set -eu
cd "$(dirname "$0")"
if [ ! -f docker-compose.yml ]; then
  echo "Run this in the directory that contains docker-compose.yml." >&2
  exit 1
fi

docker compose pull web
docker compose up -d --no-deps web
docker compose ps web
echo "Web is running the image just pulled. Other containers were left as they were."
