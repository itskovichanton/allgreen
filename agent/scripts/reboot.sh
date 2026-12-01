#!/bin/bash
#
# reboot.sh
# Reboots the machine this agent is installed on.
# Returns JSON on stdout. Does nothing when reboot is not available.
#

set -o pipefail

fail() {
    local msg
    msg=$(printf '%s' "$1" | tr -d '\n\r' | sed 's/"/\\"/g')
    printf '{"error":{"message":"%s"}}\n' "$msg"
    exit 1
}

if command -v systemctl >/dev/null 2>&1; then
    if systemctl reboot; then
        printf '%s\n' '{"result":{"rebooting":true}}'
        exit 0
    fi
    fail "systemctl reboot failed"
fi

if command -v reboot >/dev/null 2>&1; then
    if reboot; then
        printf '%s\n' '{"result":{"rebooting":true}}'
        exit 0
    fi
    fail "reboot failed"
fi

fail "This agent cannot reboot the machine (reboot is not available here)"
