#!/bin/bash
# HTTP agent. Requires shell2http on PATH (https://github.com/msoap/shell2http, MIT).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
: "${ALLGREEN_AGENT_USER:?set ALLGREEN_AGENT_USER}"
: "${ALLGREEN_AGENT_PASSWORD:?set ALLGREEN_AGENT_PASSWORD}"
PORT="${ALLGREEN_AGENT_PORT:-4001}"

exec shell2http \
  -basic-auth="${ALLGREEN_AGENT_USER}:${ALLGREEN_AGENT_PASSWORD}" \
  -form \
  -port="${PORT}" \
  GET:/get_machine_info "bash ${ROOT}/scripts/get_machine_info.sh" \
  GET:/get_service_info "bash ${ROOT}/scripts/get_service_info.sh \$v_service" \
  GET:/restart_service "bash ${ROOT}/scripts/restart_service.sh \$v_service" \
  GET:/stop_service "bash ${ROOT}/scripts/stop_service.sh \$v_service" \
  GET:/start_service "bash ${ROOT}/scripts/start_service.sh \$v_service" \
  GET:/find_services "bash ${ROOT}/scripts/find_services.sh \$v_service" \
  GET:/analyze_syslog "bash ${ROOT}/scripts/exec_analyze_systemd_logs.sh \$v_service" \
  GET:/get_port_health "bash ${ROOT}/scripts/get_port_health.sh \$port" \
  GET:/reboot "bash ${ROOT}/scripts/reboot.sh"
