#!/bin/bash

# Скрипт для фильтрации логов по systemd-юниту, PID или другим параметрам

# Функция для вывода справки
show_help() {
    echo "Использование: $0 [ПАРАМЕТРЫ]"
    echo ""
    echo "Параметры:"
    echo "  --last-hours HOURS    Количество часов для поиска (обязательно)"
    echo "  --name UNIT_NAME      Имя systemd-юнита для фильтрации"
    echo "  --pid PROCESS_PID     PID процесса для фильтрации"
    echo "  --filter PATTERN      Паттерн для дополнительной фильтрации через grep"
    echo "  --log-files FILES     Список лог-файлов через пробел (по умолчанию: /var/log/messages /var/log/syslog)"
    echo "  --help                Показать эту справку"
    echo ""
    echo "Примеры:"
    echo "  $0 --last-hours 2 --name sshd"
    echo "  $0 --last-hours 24 --pid 1234 --filter \"error\|failed\""
    echo "  $0 --last-hours 1 --name nginx --log-files \"/var/log/nginx/*.log\""
}

# Парсинг аргументов командной строки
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
                echo "Неизвестный параметр: $1"
                show_help
                exit 1
                ;;
        esac
    done
}

# Проверка обязательных параметров
validate_args() {
    if [[ -z "$LAST_HOURS" ]]; then
        echo "Ошибка: параметр --last-hours обязателен"
        show_help
        exit 1
    fi

    if [[ -z "$UNIT_NAME" && -z "$PROCESS_PID" ]]; then
        echo "Ошибка: необходимо указать либо --name, либо --pid"
        show_help
        exit 1
    fi

    if [[ -n "$UNIT_NAME" && -n "$PROCESS_PID" ]]; then
        echo "Ошибка: нельзя указывать одновременно --name и --pid"
        show_help
        exit 1
    fi
}

# Основная функция поиска логов
search_logs() {
    local since_time=$(date -d "-${LAST_HOURS} hours" '+%Y-%m-%d %H:%M:%S')
    local journalctl_since=$(date -d "-${LAST_HOURS} hours" '+%Y-%m-%d %H:%M:00')

    echo "Поиск логов за последние ${LAST_HOURS} часов (с ${since_time})"
    echo "=============================================================="

    # Определение паттерна для поиска
    local search_pattern=""
    if [[ -n "$UNIT_NAME" ]]; then
        search_pattern="_SYSTEMD_UNIT=${UNIT_NAME}"
        echo "Systemd юнит: ${UNIT_NAME}"
    elif [[ -n "$PROCESS_PID" ]]; then
        search_pattern="_PID=${PROCESS_PID}"
        echo "PID процесса: ${PROCESS_PID}"
    fi

    if [[ -n "$FILTER_PATTERN" ]]; then
        echo "Дополнительный фильтр: ${FILTER_PATTERN}"
    fi
    echo ""

    # Поиск через journalctl (предпочтительный метод)
    if command -v journalctl &>/dev/null; then
        echo "=== Логи из journalctl ==="

        local journalctl_cmd="journalctl --since=\"${journalctl_since}\""

        if [[ -n "$UNIT_NAME" ]]; then
            journalctl_cmd+=" -u \"${UNIT_NAME}\""
        elif [[ -n "$PROCESS_PID" ]]; then
            journalctl_cmd+=" _PID=${PROCESS_PID}"
        fi

        if [[ -n "$FILTER_PATTERN" ]]; then
            eval "$journalctl_cmd" | grep -E "${FILTER_PATTERN}" || echo "  (нет записей, соответствующих фильтру)"
        else
            eval "$journalctl_cmd" || echo "  (нет записей)"
        fi
        echo ""
    else
        echo "journalctl не найден, поиск только в файлах логов"
        echo ""
    fi

    # Поиск в файлах логов
    echo "=== Логи из файлов ==="

    # Если LOG_FILES не заданы, используем значения по умолчанию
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
        # Проверка существования файла
        if [[ ! -e "$log_file" ]]; then
            continue
        fi

        # Проверка доступности чтения
        if [[ ! -r "$log_file" ]]; then
            echo "  Файл ${log_file}: нет прав на чтение"
            continue
        fi

        echo "  Файл: ${log_file}"

        # Поиск в файле с учетом временного диапазона
        local log_entries=""

        # Пытаемся использовать более точный временной фильтр
        if [[ -n "$UNIT_NAME" ]]; then
            # Поиск по имени systemd-юнита
            log_entries=$(awk -v since="$since_time" -v unit="$UNIT_NAME" '
            $1" "$2 >= since && /systemd\[[0-9]+\]:.*unit='"${UNIT_NAME}"'|'"${UNIT_NAME}"'\[/ {
                print
            }' "$log_file" 2>/dev/null)
        elif [[ -n "$PROCESS_PID" ]]; then
            # Поиск по PID
            log_entries=$(awk -v since="$since_time" -v pid="$PROCESS_PID" '
            $1" "$2 >= since && /\[\[?${pid}\]?\]|pid=${pid}[^0-9]/ {
                print
            }' "$log_file" 2>/dev/null)
        fi

        # Если awk не сработал, используем более простой grep
        if [[ -z "$log_entries" ]]; then
            if [[ -n "$UNIT_NAME" ]]; then
                log_entries=$(grep -E "systemd\[[0-9]+\]:.*unit=${UNIT_NAME}|${UNIT_NAME}\[" "$log_file" 2>/dev/null || true)
            elif [[ -n "$PROCESS_PID" ]]; then
                log_entries=$(grep -E "\[\[?${PROCESS_PID}\]?\]|pid=${PROCESS_PID}[^0-9]" "$log_file" 2>/dev/null || true)
            fi

            # Фильтр по времени для grep (менее точный)
            if [[ -n "$log_entries" ]]; then
                log_entries=$(echo "$log_entries" | while read -r line; do
                    echo "$line"
                done | head -1000) # Ограничиваем вывод
            fi
        fi

        # Применяем дополнительный фильтр если задан
        if [[ -n "$log_entries" ]]; then
            if [[ -n "$FILTER_PATTERN" ]]; then
                log_entries=$(echo "$log_entries" | grep -E "$FILTER_PATTERN" 2>/dev/null || true)
            fi

            if [[ -n "$log_entries" ]]; then
                echo "$log_entries"
                found_logs=true
            else
                echo "    (нет записей, соответствующих фильтру)"
            fi
        else
            echo "    (нет соответствующих записей)"
        fi
        echo ""
    done

    if [[ "$found_logs" == false ]] && [[ ${#LOG_FILES[@]} -gt 0 ]]; then
        echo "В указанных лог-файлах записей не найдено."
    fi
}

# Основной код скрипта
main() {
    # Значения по умолчанию
    LAST_HOURS=""
    UNIT_NAME=""
    PROCESS_PID=""
    FILTER_PATTERN=""
    LOG_FILES=()

    # Парсинг аргументов
    parse_args "$@"

    # Проверка аргументов
    validate_args

    # Выполнение поиска
    search_logs
}

# Запуск главной функции
main "$@"