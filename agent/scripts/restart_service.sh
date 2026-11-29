#!/bin/bash
#
# restart_service.sh
# Restarts a systemd service or docker container by name.
#
# Usage:
#   ./restart_service.sh <service_name>
#
# Logic:
#   1. If a systemd unit with this name exists — forcibly kill all
#      unit processes and run systemctl restart.
#   2. Else find a docker container with this name and docker restart.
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
    # escape quotes and newlines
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
    # list-unit-files prints the full name with suffix (.service); systemctl
    # restart/status accept the short name and append .service themselves.
    # LoadState uses the same name resolution as restart.
    local state
    state=$(systemctl show -p LoadState --value "$name" 2>/dev/null) || return 1
    [ -n "$state" ] && [ "$state" != "not-found" ]
}

if is_systemd_unit "$service_name"; then

    # disabled — only "do not start on boot"; the unit may still
    # be active (running) and should be restarted.
    # masked — unit is masked to /dev/null; systemctl restart will not start it.
    load_state=$(systemctl is-enabled "$service_name" 2>/dev/null || true)
    if [ "$load_state" = "masked" ]; then
        fail "Service $service_name is masked, refusing to restart"
    fi

    # 1.2. Get main process PID
    main_pid=$(systemctl show -p MainPID --value "$service_name" 2>/dev/null)

    # 1.3. If PID exists and is not 0 — forcibly kill the process group
    if [ -n "$main_pid" ] && [ "$main_pid" != "0" ]; then
        pgid=$(ps -o pgid= "$main_pid" 2>/dev/null | tr -d ' ')
        if [ -n "$pgid" ]; then
            # Kill the whole process group
            kill -9 -"$pgid" 2>/dev/null
        else
            # Fallback: kill only the main process
            kill -9 "$main_pid" 2>/dev/null
        fi

        # Give the system time to notice the process death
        # so systemd does not treat the unit as "active" on restart
        sleep 0.5
    fi

    # 1.4. Clear failed state (if any)
    systemctl reset-failed "$service_name" 2>/dev/null

    # 1.5. Restart
    restart_output=$(systemctl restart "$service_name" 2>&1)
    rc=$?

    if [ $rc -eq 0 ]; then
        ok "systemd"
    else
        fail "systemctl restart failed: $restart_output"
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

    # 2.1. Check container state
    state=$(docker inspect --format '{{.State.Status}}' "$service_name" 2>/dev/null)

    # If container is "dead" or "removing" — try to
    # force-remove it first
    case "$state" in
        running|paused|restarting|created|exited)
            # OK, can restart
            ;;
        dead|removing)
            # Try to kill and remove
            docker rm -f "$service_name" >/dev/null 2>&1
            fail "Container $service_name was in state '$state', removed. Please recreate it."
            ;;
        *)
            # Unknown state — try restart anyway
            ;;
    esac

    # 2.2. If container is running — forcibly kill its processes
    #      (same idea as kill -9 for systemd)
    if [ "$state" = "running" ]; then
        main_pid=$(docker inspect --format '{{.State.Pid}}' "$service_name" 2>/dev/null)
        if [ -n "$main_pid" ] && [ "$main_pid" != "0" ]; then
            # Kill main process — container will exit
            kill -9 "$main_pid" 2>/dev/null
            sleep 0.5
        fi
    fi

    # 2.3. Restart container
    restart_output=$(docker restart "$service_name" 2>&1)
    rc=$?

    if [ $rc -eq 0 ]; then
        ok "docker"
    else
        fail "docker restart failed: $restart_output"
    fi
fi

# =============================================================
# BRANCH 3: nothing found
# =============================================================
fail "Neither systemd unit nor docker container found: $service_name"