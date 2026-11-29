#!/bin/bash

# Filter logs by systemd unit, PID, or other parameters

# Help text
show_help() {
    echo "Usage: $0 [OPTIONS]"
    echo ""
    echo "Options:"
    echo "  --last-hours HOURS    Hours to search back (required)"
    echo "  --name UNIT_NAME      systemd unit name to filter"
    echo "  --pid PROCESS_PID     Process PID to filter"
    echo "  --filter PATTERN      Extra grep filter pattern"
    echo "  --log-files FILES     Space-separated log files (default: /var/log/messages /var/log/syslog)"
    echo "  --help                Show this help"
    echo ""
    echo "Examples:"
    echo "  $0 --last-hours 2 --name sshd"
    echo "  $0 --last-hours 24 --pid 1234 --filter \"error\|failed\""
    echo "  $0 --last-hours 1 --name nginx --log-files \"/var/log/nginx/*.log\""
}

# Parse command-line arguments
parse_args() {
    while [[ $# -gt 0 ]]; do
        case $1 in
            --last-hours)
                LAST_HOURS="$2"
                shift 2
                ;;
            --name)
                UNIT_NAME="$2"
                shift 2
                ;;
            --pid)
                PROCESS_PID="$2"
                shift 2
                ;;
            --filter)
                FILTER_PATTERN="$2"
                shift 2
                ;;
            --log-files)
                shift
                LOG_FILES=()
                while [[ $# -gt 0 && ! "$1" =~ ^-- ]]; do
                    LOG_FILES+=("$1")
                    shift
                done
                ;;
            --help)
                show_help
                exit 0
                ;;
            *)
                echo "Unknown option: $1"
                show_help
                exit 1
                ;;
        esac
    done
}

# Validate required parameters
validate_args() {
    if [[ -z "$LAST_HOURS" ]]; then
        echo "Error: --last-hours is required"
        show_help
        exit 1
    fi

    if [[ -z "$UNIT_NAME" && -z "$PROCESS_PID" ]]; then
        echo "Error: specify either --name or --pid"
        show_help
        exit 1
    fi

    if [[ -n "$UNIT_NAME" && -n "$PROCESS_PID" ]]; then
        echo "Error: cannot specify both --name and --pid"
        show_help
        exit 1
    fi
}

# Main log search
search_logs() {
    local since_time=$(date -d "-${LAST_HOURS} hours" '+%Y-%m-%d %H:%M:%S')
    local journalctl_since=$(date -d "-${LAST_HOURS} hours" '+%Y-%m-%d %H:%M:00')

    echo "Searching logs for the last ${LAST_HOURS} hours (since ${since_time})"
    echo "=============================================================="

    # Build search pattern
    local search_pattern=""
    if [[ -n "$UNIT_NAME" ]]; then
        search_pattern="_SYSTEMD_UNIT=${UNIT_NAME}"
        echo "Systemd unit: ${UNIT_NAME}"
    elif [[ -n "$PROCESS_PID" ]]; then
        search_pattern="_PID=${PROCESS_PID}"
        echo "Process PID: ${PROCESS_PID}"
    fi

    if [[ -n "$FILTER_PATTERN" ]]; then
        echo "Additional filter: ${FILTER_PATTERN}"
    fi
    echo ""

    # Search via journalctl (preferred)
    if command -v journalctl &>/dev/null; then
        echo "=== Logs from journalctl ==="

        local journalctl_cmd="journalctl --since=\"${journalctl_since}\""

        if [[ -n "$UNIT_NAME" ]]; then
            journalctl_cmd+=" -u \"${UNIT_NAME}\""
        elif [[ -n "$PROCESS_PID" ]]; then
            journalctl_cmd+=" _PID=${PROCESS_PID}"
        fi

        if [[ -n "$FILTER_PATTERN" ]]; then
            eval "$journalctl_cmd" | grep -E "${FILTER_PATTERN}" || echo "  (no entries matching filter)"
        else
            eval "$journalctl_cmd" || echo "  (no entries)"
        fi
        echo ""
    else
        echo "journalctl not found, searching log files only"
        echo ""
    fi

    # Search log files
    echo "=== Logs from files ==="

    # Default LOG_FILES if unset
    if [[ ${#LOG_FILES[@]} -eq 0 ]]; then
        LOG_FILES=(
            "/var/log/messages"
            "/var/log/syslog"
            "/var/log/daemon.log"
            "/var/log/kern.log"
        )
    fi

    local found_logs=false

    for log_file in "${LOG_FILES[@]}"; do
        # Check file exists
        if [[ ! -e "$log_file" ]]; then
            continue
        fi

        # Check read permission
        if [[ ! -r "$log_file" ]]; then
            echo "  File ${log_file}: no read permission"
            continue
        fi

        echo "  File: ${log_file}"

        # Search file with time range
        local log_entries=""

        # Try a tighter time filter
        if [[ -n "$UNIT_NAME" ]]; then
            # Search by systemd unit name
            log_entries=$(awk -v since="$since_time" -v unit="$UNIT_NAME" '
            $1" "$2 >= since && /systemd\[[0-9]+\]:.*unit='"${UNIT_NAME}"'|'"${UNIT_NAME}"'\[/ {
                print
            }' "$log_file" 2>/dev/null)
        elif [[ -n "$PROCESS_PID" ]]; then
            # Search by PID
            log_entries=$(awk -v since="$since_time" -v pid="$PROCESS_PID" '
            $1" "$2 >= since && /\[\[?${pid}\]?\]|pid=${pid}[^0-9]/ {
                print
            }' "$log_file" 2>/dev/null)
        fi

        # Fallback to simpler grep if awk fails
        if [[ -z "$log_entries" ]]; then
            if [[ -n "$UNIT_NAME" ]]; then
                log_entries=$(grep -E "systemd\[[0-9]+\]:.*unit=${UNIT_NAME}|${UNIT_NAME}\[" "$log_file" 2>/dev/null || true)
            elif [[ -n "$PROCESS_PID" ]]; then
                log_entries=$(grep -E "\[\[?${PROCESS_PID}\]?\]|pid=${PROCESS_PID}[^0-9]" "$log_file" 2>/dev/null || true)
            fi

            # Time filter for grep (less accurate)
            if [[ -n "$log_entries" ]]; then
                log_entries=$(echo "$log_entries" | while read -r line; do
                    echo "$line"
                done | head -1000) # Limit output
            fi
        fi

        # Apply extra filter if set
        if [[ -n "$log_entries" ]]; then
            if [[ -n "$FILTER_PATTERN" ]]; then
                log_entries=$(echo "$log_entries" | grep -E "$FILTER_PATTERN" 2>/dev/null || true)
            fi

            if [[ -n "$log_entries" ]]; then
                echo "$log_entries"
                found_logs=true
            else
                echo "    (no entries matching filter)"
            fi
        else
            echo "    (no matching entries)"
        fi
        echo ""
    done

    if [[ "$found_logs" == false ]] && [[ ${#LOG_FILES[@]} -gt 0 ]]; then
        echo "No entries found in the specified log files."
    fi
}

# Main script
main() {
    # Defaults
    LAST_HOURS=""
    UNIT_NAME=""
    PROCESS_PID=""
    FILTER_PATTERN=""
    LOG_FILES=()

    # Parse arguments
    parse_args "$@"

    # Validate arguments
    validate_args

    # Run search
    search_logs
}

# Run main
main "$@"