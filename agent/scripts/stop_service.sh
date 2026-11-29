#!/bin/bash
#
# stop_service.sh
# Останавливает systemd-сервис или docker-контейнер по имени.
#
# Использование:
#   ./stop_service.sh <service_name>
#
# Логика:
#   1. Если существует systemd-юнит с таким именем — жёстко убиваем все
#      процессы юнита и делаем systemctl stop.
#   2. Иначе ищем docker-контейнер с таким именем и делаем docker stop.
#   3. Иначе возвращаем ошибку.
#
# Возвращает JSON в stdout.

set -o pipefail

service_name="$1"

# === Проверка аргумента ===
if [ -z "$service_name" ]; then
    printf '%s\n' '{"error":{"message":"Не указано имя сервиса"}}'
    exit 1
fi

# === Функция ответа об ошибке ===
fail() {
    local msg="$1"
    msg=$(printf '%s' "$msg" | tr -d '\n\r' | sed 's/"/\\"/g')
    printf '{"error":{"message":"%s"}}\n' "$msg"
    exit 1
}

# === Функция ответа об успехе ===
ok() {
    local kind="$1"  # "systemd" или "docker"
    printf '{"result":"ok","type":"%s"}\n' "$kind"
    exit 0
}

# =============================================================
# ВЕТКА 1: systemd
# =============================================================
is_systemd_unit() {
    local name="$1"
    # list-unit-files печатает полное имя с суффиксом (.service), а systemctl
    # stop/status короткое имя принимают и дописывают .service сами.
    # LoadState использует то же разрешение имени, что и stop.
    local state
    state=$(systemctl show -p LoadState --value "$name" 2>/dev/null) || return 1
    [ -n "$state" ] && [ "$state" != "not-found" ]
}

if is_systemd_unit "$service_name"; then

    # 1.1. Проверяем состояние юнита
    active_state=$(systemctl is-active "$service_name" 2>/dev/null || true)
    load_state=$(systemctl is-enabled "$service_name" 2>/dev/null || true)

    # Если юнит уже неактивен — нечего останавливать
    if [ "$active_state" = "inactive" ]; then
        ok "systemd"
    fi

    # Если юнит в failed — уже не работает, но можно сбросить состояние
    if [ "$active_state" = "failed" ]; then
        systemctl reset-failed "$service_name" 2>/dev/null
        ok "systemd"
    fi

    # 1.2. Получаем PID основного процесса
    main_pid=$(systemctl show -p MainPID --value "$service_name" 2>/dev/null)

    # 1.3. Если PID существует и не равен 0 — жёстко убиваем всю группу процессов
    if [ -n "$main_pid" ] && [ "$main_pid" != "0" ]; then
        pgid=$(ps -o pgid= "$main_pid" 2>/dev/null | tr -d ' ')
        if [ -n "$pgid" ]; then
            # Убиваем всю группу процессов
            kill -9 -"$pgid" 2>/dev/null
        else
            # Fallback: убиваем только главный процесс
            kill -9 "$main_pid" 2>/dev/null
        fi

        # Даём системе время «увидеть» смерть процесса
        sleep 0.5
    fi

    # 1.4. Сбрасываем failed-состояние (на случай, если оно возникло после kill)
    systemctl reset-failed "$service_name" 2>/dev/null

    # 1.5. Останавливаем сервис
    stop_output=$(systemctl stop "$service_name" 2>&1)
    rc=$?

    if [ $rc -eq 0 ]; then
        ok "systemd"
    else
        # Если сервис уже был остановлен, systemctl может вернуть ошибку,
        # но фактически всё ок. Проверим ещё раз.
        active_state=$(systemctl is-active "$service_name" 2>/dev/null || true)
        if [ "$active_state" = "inactive" ] || [ "$active_state" = "failed" ]; then
            ok "systemd"
        fi
        fail "systemctl stop failed: $stop_output"
    fi
fi

# =============================================================
# ВЕТКА 2: docker
# =============================================================
is_docker_container() {
    local name="$1"
    command -v docker >/dev/null 2>&1 || return 1
    docker inspect "$name" >/dev/null 2>&1
}

if is_docker_container "$service_name"; then

    # 2.1. Проверяем состояние контейнера
    state=$(docker inspect --format '{{.State.Status}}' "$service_name" 2>/dev/null)

    case "$state" in
        running|paused|restarting)
            # OK, можно останавливать
            ;;
        created|exited)
            # Уже остановлен — нечего делать
            ok "docker"
            ;;
        dead|removing)
            # Пытаемся принудительно удалить
            docker rm -f "$service_name" >/dev/null 2>&1
            fail "Container $service_name was in state '$state', removed"
            ;;
        *)
            # Неизвестное состояние — пробуем остановить
            ;;
    esac

    # 2.2. Если контейнер запущен — жёстко убиваем его процессы
    if [ "$state" = "running" ] || [ "$state" = "paused" ]; then
        main_pid=$(docker inspect --format '{{.State.Pid}}' "$service_name" 2>/dev/null)
        if [ -n "$main_pid" ] && [ "$main_pid" != "0" ]; then
            # Убиваем главный процесс — контейнер сам завершится
            kill -9 "$main_pid" 2>/dev/null
            sleep 0.5
        fi
    fi

    # 2.3. Останавливаем контейнер
    # После kill -9 контейнер может быть уже не running.
    # docker stop в этом случае вернёт ошибку "already stopped".
    # Это не ошибка — просто проверяем финальное состояние.
    stop_output=$(docker stop "$service_name" 2>&1)
    rc=$?

    if [ $rc -eq 0 ]; then
        ok "docker"
    else
        # Проверяем финальное состояние
        final_state=$(docker inspect --format '{{.State.Status}}' "$service_name" 2>/dev/null)
        if [ "$final_state" = "exited" ] || [ "$final_state" = "created" ]; then
            ok "docker"
        fi
        fail "docker stop failed: $stop_output"
    fi
fi

# =============================================================
# ВЕТКА 3: ничего не найдено
# =============================================================
fail "Neither systemd unit nor docker container found: $service_name"