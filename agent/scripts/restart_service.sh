#!/bin/bash
#
# restart_service.sh
# Перезапускает systemd-сервис или docker-контейнер по имени.
#
# Использование:
#   ./restart_service.sh <service_name>
#
# Логика:
#   1. Если существует systemd-юнит с таким именем — жёстко убиваем все
#      процессы юнита и делаем systemctl restart.
#   2. Иначе ищем docker-контейнер с таким именем и делаем docker restart.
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
    # экранируем кавычки и переносы строк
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
    # restart/status короткое имя принимают и дописывают .service сами.
    # LoadState использует то же разрешение имени, что и restart.
    local state
    state=$(systemctl show -p LoadState --value "$name" 2>/dev/null) || return 1
    [ -n "$state" ] && [ "$state" != "not-found" ]
}

if is_systemd_unit "$service_name"; then

    # disabled — только «не стартовать при загрузке»: юнит при этом может
    # быть active (running), и его надо рестартовать.
    # masked — юнит подменён на /dev/null, systemctl restart его не поднимет.
    load_state=$(systemctl is-enabled "$service_name" 2>/dev/null || true)
    if [ "$load_state" = "masked" ]; then
        fail "Service $service_name is masked, refusing to restart"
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
        # чтобы systemd не считал юнит "active" при рестарте
        sleep 0.5
    fi

    # 1.4. Сбрасываем failed-состояние (если юнит в нём)
    systemctl reset-failed "$service_name" 2>/dev/null

    # 1.5. Рестартуем
    restart_output=$(systemctl restart "$service_name" 2>&1)
    rc=$?

    if [ $rc -eq 0 ]; then
        ok "systemd"
    else
        fail "systemctl restart failed: $restart_output"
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

    # Если контейнер в состоянии "dead" или "removing" — сначала попробуем
    # его остановить принудительно, потом запустить
    case "$state" in
        running|paused|restarting|created|exited)
            # OK, можно рестартовать
            ;;
        dead|removing)
            # Пытаемся убить и удалить
            docker rm -f "$service_name" >/dev/null 2>&1
            fail "Container $service_name was in state '$state', removed. Please recreate it."
            ;;
        *)
            # Неизвестное состояние — пробуем рестарт
            ;;
    esac

    # 2.2. Если контейнер запущен — жёстко убиваем его процессы
    #      (аналог kill -9 для systemd)
    if [ "$state" = "running" ]; then
        main_pid=$(docker inspect --format '{{.State.Pid}}' "$service_name" 2>/dev/null)
        if [ -n "$main_pid" ] && [ "$main_pid" != "0" ]; then
            # Убиваем главный процесс — контейнер сам завершится
            kill -9 "$main_pid" 2>/dev/null
            sleep 0.5
        fi
    fi

    # 2.3. Рестартуем контейнер
    restart_output=$(docker restart "$service_name" 2>&1)
    rc=$?

    if [ $rc -eq 0 ]; then
        ok "docker"
    else
        fail "docker restart failed: $restart_output"
    fi
fi

# =============================================================
# ВЕТКА 3: ничего не найдено
# =============================================================
fail "Neither systemd unit nor docker container found: $service_name"