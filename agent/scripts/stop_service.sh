#!/bin/bash
#
# stop_service.sh
# Stops a systemd service or docker container by name.
#
# Usage:
#   ./stop_service.sh <service_name>
#
# Logic:
#   1. If a systemd unit with this name exists — forcibly kill all
#      unit processes and run systemctl stop.
#   2. Else find a docker container with this name and docker stop.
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
    # list-unit-files prints the full name with suffix (.service); systemctl
    # stop/status accept the short name and append .service themselves.
    # LoadState uses the same name resolution as stop.
    local state
    state=$(systemctl show -p LoadState --value "$name" 2>/dev/null) || return 1
    [ -n "$state" ] && [ "$state" != "not-found" ]
}

if is_systemd_unit "$service_name"; then

    # 1.1. Check unit state
    active_state=$(systemctl is-active "$service_name" 2>/dev/null || true)
    load_state=$(systemctl is-enabled "$service_name" 2>/dev/null || true)

    # If unit is already inactive — nothing to stop
    if [ "$active_state" = "inactive" ]; then
        ok "systemd"
    fi

    # If unit is failed — not running, but we can reset state
    if [ "$active_state" = "failed" ]; then
        systemctl reset-failed "$service_name" 2>/dev/null
        ok "systemd"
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
        sleep 0.5
    fi

    # 1.4. Clear failed state (in case it appeared after kill)
    systemctl reset-failed "$service_name" 2>/dev/null

    # 1.5. Stop the service
    stop_output=$(systemctl stop "$service_name" 2>&1)
    rc=$?

    if [ $rc -eq 0 ]; then
        ok "systemd"
    else
        # If service was already stopped, systemctl may error,
        # but that is fine. Check again.
        active_state=$(systemctl is-active "$service_name" 2>/dev/null || true)
        if [ "$active_state" = "inactive" ] || [ "$active_state" = "failed" ]; then
            ok "systemd"
        fi
        fail "systemctl stop failed: $stop_output"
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

    case "$state" in
        running|paused|restarting)
            # OK, can stop
            ;;
        created|exited)
            # Already stopped — nothing to do
            ok "docker"
            ;;
        dead|removing)
            # Try forced removal
            docker rm -f "$service_name" >/dev/null 2>&1
            fail "Container $service_name was in state '$state', removed"
            ;;
        *)
            # Unknown state — try stop
            ;;
    esac

    # 2.2. If container is running — forcibly kill its processes
    if [ "$state" = "running" ] || [ "$state" = "paused" ]; then
        main_pid=$(docker inspect --format '{{.State.Pid}}' "$service_name" 2>/dev/null)
        if [ -n "$main_pid" ] && [ "$main_pid" != "0" ]; then
            # Kill main process — container will exit
            kill -9 "$main_pid" 2>/dev/null
            sleep 0.5
        fi
    fi

    # 2.3. Stop container
    # After kill -9 the container may no longer be running.
    # docker stop may then return "already stopped".
    # Not an error — just verify final state.
    stop_output=$(docker stop "$service_name" 2>&1)
    rc=$?

    if [ $rc -eq 0 ]; then
        ok "docker"
    else
        # Check final state
        final_state=$(docker inspect --format '{{.State.Status}}' "$service_name" 2>/dev/null)
        if [ "$final_state" = "exited" ] || [ "$final_state" = "created" ]; then
            ok "docker"
        fi
        fail "docker stop failed: $stop_output"
    fi
fi

# =============================================================
# BRANCH 3: nothing found
# =============================================================
fail "Neither systemd unit nor docker container found: $service_name"