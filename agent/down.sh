#!/bin/sh
# Stop the agent container started by up.sh.
set -eu
NAME=allgreen-agent
if docker rm -f "$NAME" >/dev/null 2>&1; then
  echo "Agent container ${NAME} stopped."
else
  echo "Agent container ${NAME} is not running."
fi
