#!/bin/bash
#
# start_service.sh
# Starts a systemd service or docker container by name.
#
# Usage:
#   ./start_service.sh <service_name>
#
# Logic:
#   1. If a systemd unit with this name exists — clear the failed state
#      and run systemctl start. Running processes are never killed.
#   2. Else find a docker container with this name and docker start.
#   3. Else return an error.
#
# Returns JSON on stdout.

set -o pipefail

service_name="$1"

# === Argument check ===
if [ -z "$service_name" ]; then
    printf '%s\n' '{"error":{"message":"Service name not specified"}}'
    exit 1
fi

# === Error response helper ===
fail() {
    local msg="$1"
    msg=$(printf '%s' "$msg" | tr -d '\n\r' | sed 's/"/\\"/g')
    printf '{"error":{"message":"%s"}}\n' "$msg"
    exit 1
}

# === Success response helper ===
ok() {
    local kind="$1"  # "systemd" or "docker"
    printf '{"result":"ok","type":"%s"}\n' "$kind"
    exit 0
}

# =============================================================
# BRANCH 1: systemd
# =============================================================
is_systemd_unit() {
    local name="$1"
    local state
    state=$(systemctl show -p LoadState --value "$name" 2>/dev/null) || return 1
    [ -n "$state" ] && [ "$state" != "not-found" ]
}

if is_systemd_unit "$service_name"; then

    # masked — unit is masked to /dev/null; systemctl start will not start it.
    load_state=$(systemctl is-enabled "$service_name" 2>/dev/null || true)
    if [ "$load_state" = "masked" ]; then
        fail "Service $service_name is masked, refusing to start"
    fi

    # Already running — nothing to do
    active_state=$(systemctl is-active "$service_name" 2>/dev/null || true)
    if [ "$active_state" = "active" ]; then
        ok "systemd"
    fi

    # Clear failed state (if any) so the start rate limit does not block it
    systemctl reset-failed "$service_name" 2>/dev/null

    start_output=$(systemctl start "$service_name" 2>&1)
    rc=$?

    if [ $rc -eq 0 ]; then
        ok "systemd"
    else
        fail "systemctl start failed: $start_output"
    fi
fi

# =============================================================
# BRANCH 2: docker
# =============================================================
is_docker_container() {
    local name="$1"
    command -v docker >/dev/null 2>&1 || return 1
    docker inspect "$name" >/dev/null 2>&1
}

if is_docker_container "$service_name"; then

    state=$(docker inspect --format '{{.State.Status}}' "$service_name" 2>/dev/null)

    case "$state" in
        running|restarting)
            # Already running — nothing to do
            ok "docker"
            ;;
        paused)
            unpause_output=$(docker unpause "$service_name" 2>&1) || fail "docker unpause failed: $unpause_output"
            ok "docker"
            ;;
        dead|removing)
            fail "Container $service_name is in state '$state'. Please recreate it."
            ;;
        *)
            # created, exited or unknown — try start
            ;;
    esac

    start_output=$(docker start "$service_name" 2>&1)
    rc=$?

    if [ $rc -eq 0 ]; then
        ok "docker"
    else
        fail "docker start failed: $start_output"
    fi
fi

# =============================================================
# BRANCH 3: nothing found
# =============================================================
fail "Neither systemd unit nor docker container found: $service_name"
