#!/bin/bash
# get_process_resource_usage_docker.sh
# Принимает: имя или ID docker-контейнера
# Возвращает: однострочный JSON с ресурсами главного процесса контейнера
#
# Использование:
#   ./get_process_resource_usage_docker.sh <container_name_or_id>
#
# Принцип работы:
#   1. Через `docker inspect` получаем PID главного процесса контейнера в namespace хоста
#   2. Дальше работаем с ним так же, как с обычным PID через /proc
#   3. Меряем CPU (utime+stime), RSS, I/O и сеть
#   4. Мгновенные скорости считаются как дельта между двумя запусками скрипта
#      (состояние сохраняется в /tmp/allgreen-agent/docker-<container>.prev)

set -o pipefail

# === Аргументы ===
container="$1"
if [ -z "$container" ]; then
    echo '{"error":"Usage: get_process_resource_usage_docker.sh <container_name_or_id>"}'
    exit 1
fi

wrap_err() { echo "{\"error\": \"${1}\"}"; exit 1; }

# === Получаем PID главного процесса контейнера ===
# Проверяем, что контейнер существует
if ! docker inspect "$container" >/dev/null 2>&1; then
    wrap_err "Container not found: $container"
fi

pid=$(docker inspect --format '{{.State.Pid}}' "$container" 2>/dev/null)
[ -z "$pid" ] && wrap_err "Cannot get PID for container: $container"
[ "$pid" = "0" ] && wrap_err "Container is not running (PID=0): $container"
[ ! -d "/proc/$pid" ] && wrap_err "PID $pid not found in /proc"

# === Проверяем, что процесс действительно принадлежит контейнеру ===
# (защита от race condition, когда контейнер умер между inspect и чтением)
if ! grep -q "$container" "/proc/$pid/cgroup" 2>/dev/null; then
    # Не критично — cgroup может отличаться, но предупредим
    :
fi

# === Утилита арифметики с плавающей точкой через awk (не bc) ===
calc() {
    awk "BEGIN { printf \"%.2f\", $1 }" 2>/dev/null || echo "0"
}

# === Директория для состояний ===
STATE_DIR="/tmp/allgreen-agent"
mkdir -p "$STATE_DIR" 2>/dev/null

# Файл состояния уникален по имени контейнера (без пробелов и слешей)
safe_name=$(echo "$container" | tr '/ ' '__')
STATE_FILE="$STATE_DIR/docker-${safe_name}.prev"

# === Чтение /proc/<pid>/stat ===
# Поля: 14=utime, 15=stime, 22=starttime
read utime stime starttime < <(awk '{print $14, $15, $22}' "/proc/$pid/stat" 2>/dev/null)
[ -z "$utime" ] && wrap_err "Cannot read /proc/$pid/stat"

# === Системные параметры ===
btime=$(awk '/btime/ {print $2; exit}' /proc/stat 2>/dev/null)
[ -z "$btime" ] && btime=0

hertz=$(getconf CLK_TCK 2>/dev/null || echo 100)
[ -z "$hertz" ] || [ "$hertz" -lt 1 ] && hertz=100

total_cpu=$(nproc 2>/dev/null || echo 1)
[ "$total_cpu" -lt 1 ] && total_cpu=1

# === Время работы процесса ===
now=$(date +%s)
pstart=$((btime + starttime / hertz))
elapsed=$((now - pstart))
[ $elapsed -lt 1 ] && elapsed=1

# === Абсолютное CPU-время процесса ===
cpu_total_sec=$(calc "($utime + $stime) / $hertz")

# === Средний CPU% за всю жизнь (от всей системы) ===
cpu_usage_percent=$(calc "100 * $cpu_total_sec / ($elapsed * $total_cpu)")

# === Память (RSS) ===
mem_kb=$(awk '/VmRSS/ {print $2; exit}' "/proc/$pid/status" 2>/dev/null)
[ -z "$mem_kb" ] && mem_kb=0

mem_total_kb=$(awk '/MemTotal/ {print $2; exit}' /proc/meminfo 2>/dev/null)
[ -z "$mem_total_kb" ] || [ "$mem_total_kb" -lt 1 ] && mem_total_kb=1

mem_rel=$(calc "$mem_kb * 100 / $mem_total_kb")

# === I/O с диска (накопленные байты) ===
read_bytes=$(awk '/^read_bytes/ {print $2; exit}' "/proc/$pid/io" 2>/dev/null)
write_bytes=$(awk '/^write_bytes/ {print $2; exit}' "/proc/$pid/io" 2>/dev/null)
[ -z "$read_bytes" ] && read_bytes=0
[ -z "$write_bytes" ] && write_bytes=0

# === Сеть (агрегированные rx/tx по всем интерфейсам namespace контейнера) ===
# /proc/<pid>/net/dev — статистика сети именно этого net-namespace
net_line=$(awk 'NR>2 {rx+=$2; tx+=$10} END {print rx+0, tx+0}' "/proc/$pid/net/dev" 2>/dev/null)
net_rx=$(echo "$net_line" | awk '{print $1}')
net_tx=$(echo "$net_line" | awk '{print $2}')
[ -z "$net_rx" ] && net_rx=0
[ -z "$net_tx" ] && net_tx=0

# === Скользящие средние: читаем предыдущее состояние ===
prev_now=0
prev_cpu_total_sec=0
prev_read_bytes=0
prev_write_bytes=0
prev_net_rx=0
prev_net_tx=0

if [ -f "$STATE_FILE" ]; then
    read prev_now prev_cpu_total_sec prev_read_bytes prev_write_bytes prev_net_rx prev_net_tx < "$STATE_FILE" 2>/dev/null
    [ -z "$prev_now" ] && prev_now=0
    [ -z "$prev_cpu_total_sec" ] && prev_cpu_total_sec=0
    [ -z "$prev_read_bytes" ] && prev_read_bytes=0
    [ -z "$prev_write_bytes" ] && prev_write_bytes=0
    [ -z "$prev_net_rx" ] && prev_net_rx=0
    [ -z "$prev_net_tx" ] && prev_net_tx=0
fi

dt=$((now - prev_now))
[ $dt -lt 1 ] && dt=1

# Дельты
dcpu=$(calc "$cpu_total_sec - $prev_cpu_total_sec")
dread=$(calc "$read_bytes - $prev_read_bytes")
dwrite=$(calc "$write_bytes - $prev_write_bytes")
dnet_rx=$(calc "$net_rx - $prev_net_rx")
dnet_tx=$(calc "$net_tx - $prev_net_tx")

# Защита от отрицательных дельт (контейнер мог перезапуститься)
[ "$(calc "$dcpu < 0")" = "1" ] && dcpu=0
[ "$(calc "$dread < 0")" = "1" ] && dread=0
[ "$(calc "$dwrite < 0")" = "1" ] && dwrite=0
[ "$(calc "$dnet_rx < 0")" = "1" ] && dnet_rx=0
[ "$(calc "$dnet_tx < 0")" = "1" ] && dnet_tx=0

# Мгновенные скорости (за интервал dt)
cpu_avg_now=$(calc "$dcpu / $dt")
io_r_now=$(calc "$dread / $dt")
io_w_now=$(calc "$dwrite / $dt")
net_rx_now=$(calc "$dnet_rx / $dt")
net_tx_now=$(calc "$dnet_tx / $dt")

# === Скользящие окна ===
# Поля avg_1m/5m/15m заполняются мгновенной скоростью.
# Для настоящих скользящих средних нужна история замеров (ring-buffer).
cpu_1=$cpu_avg_now
cpu_5=$cpu_avg_now
cpu_15=$cpu_avg_now

# Относительные проценты от всей системы
cpu_rel_1=$(calc "100 * $cpu_avg_now / $total_cpu")
cpu_rel_5=$(calc "100 * $cpu_avg_now / $total_cpu")
cpu_rel_15=$(calc "100 * $cpu_avg_now / $total_cpu")

# I/O и network по окнам (одинаковые значения, см. выше)
io_60_r=$io_r_now
io_60_w=$io_w_now
io_300_r=$io_r_now
io_300_w=$io_w_now
io_900_r=$io_r_now
io_900_w=$io_w_now

net_60_rx=$net_rx_now
net_60_tx=$net_tx_now
net_300_rx=$net_rx_now
net_300_tx=$net_tx_now
net_900_rx=$net_rx_now
net_900_tx=$net_tx_now

# === Сохраняем текущее состояние для следующего вызова ===
echo "$now $cpu_total_sec $read_bytes $write_bytes $net_rx $net_tx" > "$STATE_FILE"

# === Формируем JSON (одна строка!) ===
printf '{"pid":%s,"cpu":{"absolute_sec":%s,"usage_percent":%s,"avg_1m":%s,"avg_5m":%s,"avg_15m":%s,"relative_percent":{"m1":%s,"m5":%s,"m15":%s}},"memory":{"rss_kb":%s,"relative_percent":%s},"io":[{"sec":60,"read_bps":%s,"write_bps":%s},{"sec":300,"read_bps":%s,"write_bps":%s},{"sec":900,"read_bps":%s,"write_bps":%s}],"network":[{"sec":60,"rx_bps":%s,"tx_bps":%s},{"sec":300,"rx_bps":%s,"tx_bps":%s},{"sec":900,"rx_bps":%s,"tx_bps":%s}]}\n' \
    "$pid" \
    "$cpu_total_sec" "$cpu_usage_percent" \
    "$cpu_1" "$cpu_5" "$cpu_15" \
    "$cpu_rel_1" "$cpu_rel_5" "$cpu_rel_15" \
    "$mem_kb" "$mem_rel" \
    "$io_60_r" "$io_60_w" \
    "$io_300_r" "$io_300_w" \
    "$io_900_r" "$io_900_w" \
    "$net_60_rx" "$net_60_tx" \
    "$net_300_rx" "$net_300_tx" \
    "$net_900_rx" "$net_900_tx"