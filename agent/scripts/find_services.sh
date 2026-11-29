#!/bin/bash
#
# find_services.sh
# Находит все systemd-сервисы и docker-контейнеры с именами,
# начинающимися на "allgreen__", и выводит JSON-отчёт.
#
# Аргументов НЕ принимает.
#
# Зависимости: bash, awk, sed, tr, systemctl, docker (опционально),
#              ss / netstat / lsof (хотя бы одно для определения порта),
#              python3 (для надёжной валидации JSON),
#              скрипты get_process_resource_usage.sh и
#              get_process_resource_usage_docker.sh в
#              /opt/allgreen-agent/scripts/
#
# jq не используется.

set -o pipefail

PREFIX="allgreen__"

# === Экранирование строки для JSON ===
json_escape() {
    local str="$1"
    str="${str//\\/\\\\}"
    str="${str//\"/\\\"}"
    str="${str//$'\n'/\\n}"
    str="${str//$'\r'/\\r}"
    str="${str//$'\t'/\\t}"
    printf '%s' "$str"
}

# === Получение порта по PID ===
get_port_for_pid() {
    local pid="$1"
    local port=""
    local status=""

    local ss_output
    ss_output=$(ss -lntp 2>/dev/null | grep -w "pid=$pid" | head -1)
    if [ -n "$ss_output" ]; then
        port=$(echo "$ss_output" | grep -oE ':[0-9]{1,5}' | tail -1 | cut -d':' -f2)
        status=$(echo "$ss_output" | awk '{print $1}')
        [ -z "$status" ] && status="UNKNOWN"
    fi

    if [ -z "$port" ]; then
        local netstat_output
        netstat_output=$(netstat -lntp 2>/dev/null | grep -w "$pid/")
        if [ -n "$netstat_output" ]; then
            port=$(echo "$netstat_output" | grep -oE ':[0-9]{1,5}' | head -1 | cut -d':' -f2)
            status=$(echo "$netstat_output" | awk '{print $1}')
        fi
    fi

    if [ -z "$port" ]; then
        local lsof_output
        lsof_output=$(lsof -i -P -n 2>/dev/null | grep -w "$pid")
        if [ -n "$lsof_output" ]; then
            port=$(echo "$lsof_output" | grep -oE ':[0-9]{1,5}' | head -1 | cut -d':' -f2)
            if [[ "$lsof_output" == *"LISTEN"* ]]; then
                status="LISTEN"
            else
                status="ESTABLISHED"
            fi
        fi
    fi

    printf '%s|%s' "$port" "$status"
}

# === Валидация и сжатие resource_usage через python3 ===
normalize_usage() {
    local raw="$1"
    if [ -z "$raw" ]; then
        printf '%s' '{}'
        return
    fi

    local result
    result=$(printf '%s' "$raw" | python3 -c '
import sys, json
try:
    data = json.load(sys.stdin)
    if not isinstance(data, dict):
        print("{}")
    else:
        print(json.dumps(data, separators=(",", ":"), ensure_ascii=False))
except Exception:
    print("{}")
' 2>/dev/null)

    if [ -z "$result" ]; then
        printf '%s' '{}'
    else
        printf '%s' "$result"
    fi
}

# === Обработка systemd-сервиса ===
# Возвращает ОДНУ строку без \n внутри, но с \n в конце.
process_service() {
    local service_name="$1"

    local service_status service_substate service_load service_pid
    service_status=$(systemctl show -p ActiveState --value "$service_name" 2>/dev/null)
    service_substate=$(systemctl show -p SubState --value "$service_name" 2>/dev/null)
    service_load=$(systemctl show -p ActiveEnterTimestamp --value "$service_name" 2>/dev/null)
    service_pid=$(systemctl show -p MainPID --value "$service_name" 2>/dev/null)

    local port_from_pid=""
    local port_status="NONE"
    local usage='{}'

    if [ -n "$service_pid" ] && [ "$service_pid" != "0" ]; then
        local port_info
        port_info=$(get_port_for_pid "$service_pid")
        port_from_pid=$(printf '%s' "$port_info" | cut -d'|' -f1)
        port_status=$(printf '%s' "$port_info" | cut -d'|' -f2)
        [ -z "$port_status" ] && port_status="NONE"

        local raw_usage
        raw_usage=$(bash /opt/allgreen-agent/scripts/get_process_resource_usage.sh "$service_pid" 2>/dev/null)
        usage=$(normalize_usage "$raw_usage")
    fi

    local name_escaped status_escaped active_escaped load_escaped
    local last_start_escaped port_status_escaped
    name_escaped=$(json_escape "$service_name")
    status_escaped=$(json_escape "$service_status")
    active_escaped=$(json_escape "$service_substate")
    load_escaped=$(json_escape "$service_status")
    last_start_escaped=$(json_escape "$service_load")
    port_status_escaped=$(json_escape "$port_status")

    local pid_value="${service_pid:-null}"
    [ "$pid_value" = "0" ] && pid_value="null"

    local port_value="null"
    if [ -n "$port_from_pid" ] && [[ "$port_from_pid" =~ ^[0-9]+$ ]]; then
        port_value="$port_from_pid"
    fi

    # Гарантируем одну строку + перенос в конце
    printf '{"service_type":"systemd","name":"%s","status":"%s","active":"%s","load":"%s","last_start":"%s","port_status":"%s","pid":%s,"port":%s,"resource_usage":%s}\n' \
        "$name_escaped" "$status_escaped" "$active_escaped" "$load_escaped" \
        "$last_start_escaped" "$port_status_escaped" "$pid_value" "$port_value" "$usage" \
        | tr -d '\r'
}

# === Обработка docker-контейнера ===
process_container() {
    local container_id="$1"
    local container_name="$2"
    local container_image="$3"
    local container_status_full="$4"
    local container_ports="$5"
    local container_created="$6"

    local service_pid=""
    service_pid=$(docker inspect --format '{{.State.Pid}}' "$container_id" 2>/dev/null)
    [ -z "$service_pid" ] && service_pid=0

    local port_from_pid=""
    local ports_clean
    ports_clean=$(printf '%s' "$container_ports" | tr -d ' ')
    if [[ "$ports_clean" =~ :([0-9]+)-\> ]]; then
        port_from_pid="${BASH_REMATCH[1]}"
    fi

    local port_status="NONE"
    if [ -n "$service_pid" ] && [ "$service_pid" != "0" ] && [ -n "$port_from_pid" ]; then
        local real_port_info
        real_port_info=$(get_port_for_pid "$service_pid")
        local real_port_status
        real_port_status=$(printf '%s' "$real_port_info" | cut -d'|' -f2)
        if [ -n "$real_port_status" ] && [ "$real_port_status" != "NONE" ]; then
            port_status="$real_port_status"
        else
            port_status="LISTEN"
        fi
    fi

    local service_status="inactive"
    local service_substate="stopped"
    if [[ "$container_status_full" == Up* ]]; then
        service_status="active"
        service_substate="running"
    elif [[ "$container_status_full" == Exited* ]]; then
        service_status="inactive"
        service_substate="exited"
    fi

    local last_start="$container_created"

    local usage='{}'
    if [ -n "$service_pid" ] && [ "$service_pid" != "0" ]; then
        local raw_usage
        raw_usage=$(bash /opt/allgreen-agent/scripts/get_process_resource_usage_docker.sh "$container_name" 2>/dev/null)
        usage=$(normalize_usage "$raw_usage")
    fi

    local name_escaped status_escaped active_escaped load_escaped
    local last_start_escaped port_status_escaped image_escaped
    name_escaped=$(json_escape "$container_name")
    status_escaped=$(json_escape "$service_status")
    active_escaped=$(json_escape "$service_substate")
    load_escaped=$(json_escape "$service_status")
    last_start_escaped=$(json_escape "$last_start")
    port_status_escaped=$(json_escape "$port_status")
    image_escaped=$(json_escape "$container_image")

    local pid_value="${service_pid:-null}"
    [ "$service_pid" = "0" ] && pid_value="null"

    local port_value="null"
    if [ -n "$port_from_pid" ] && [[ "$port_from_pid" =~ ^[0-9]+$ ]]; then
        port_value="$port_from_pid"
    fi

    printf '{"service_type":"docker","name":"%s","image":"%s","status":"%s","active":"%s","load":"%s","last_start":"%s","port_status":"%s","pid":%s,"port":%s,"resource_usage":%s}\n' \
        "$name_escaped" "$image_escaped" "$status_escaped" "$active_escaped" \
        "$load_escaped" "$last_start_escaped" "$port_status_escaped" \
        "$pid_value" "$port_value" "$usage" \
        | tr -d '\r'
}

# Экспорт для параллельной обработки через xargs
export -f process_service
export -f process_container
export -f json_escape
export -f normalize_usage
export -f get_port_for_pid

# === Сбор элементов ===
items_list=""

# 1. systemd-сервисы с префиксом allgreen__
while IFS= read -r service_name; do
    [ -z "$service_name" ] && continue
    case "$service_name" in
        "$PREFIX"*)
            items_list="$items_list"systemd"|"$service_name"\n"
            ;;
    esac
done < <(systemctl list-units --type=service --all --no-pager --no-legend 2>/dev/null \
            | tr -d '●' \
            | awk '{print $1}')

# 2. docker-контейнеры с префиксом allgreen__
if command -v docker >/dev/null 2>&1; then
    while IFS= read -r container_line; do
        [ -z "$container_line" ] && continue
        container_id=$(printf '%s' "$container_line" | cut -d'|' -f1)
        container_name=$(printf '%s' "$container_line" | cut -d'|' -f2)

        case "$container_name" in
            "$PREFIX"*)
                encoded=$(printf '%s' "$container_line" | base64 -w0 2>/dev/null || printf '%s' "$container_line" | base64)
                items_list="$items_list"docker"|"$encoded"\n"
                ;;
        esac
    done < <(docker ps --format '{{.ID}}|{{.Names}}|{{.Image}}|{{.Status}}|{{.Ports}}|{{.CreatedAt}}' 2>/dev/null)
fi

# === Пустой результат ===
if [ -z "$items_list" ] || [ "$(printf '%s' "$items_list" | tr -d '[:space:]')" = "" ]; then
    echo '{"result": []}'
    exit 0
fi

# === Параллельная обработка ===
# Каждый воркер пишет ОДИН JSON-объект + \n в TMP_OUT.
TMP_OUT=$(mktemp)

printf '%b' "$items_list" \
    | grep -v '^$' \
    | xargs -d '\n' -P 20 -I {} bash -c '
        line="{}"
        type="${line%%|*}"
        rest="${line#*|}"
        case "$type" in
            systemd)
                process_service "$rest"
                ;;
            docker)
                decoded=$(printf "%s" "$rest" | base64 -d 2>/dev/null)
                IFS="|" read -r c_id c_name c_image c_status c_ports c_created <<< "$decoded"
                process_container "$c_id" "$c_name" "$c_image" "$c_status" "$c_ports" "$c_created"
                ;;
        esac
    ' _ {} > "$TMP_OUT"

# === Финальный JSON ===
# Каждый объект в TMP_OUT на отдельной строке.
# awk склеивает через запятую, пропуская пустые строки.
{
    printf '{"result": ['
    awk '
        BEGIN { first=1 }
        {
            # Пропускаем пустые строки и всё, что не начинается с {
            if ($0 !~ /^\{/) next
            if (first) { printf "%s", $0; first=0 }
            else       { printf ",%s", $0 }
        }
    ' "$TMP_OUT"
    printf ']}\n'
}

rm -f "$TMP_OUT"