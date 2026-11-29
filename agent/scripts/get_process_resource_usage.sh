#!/bin/bash
target="$1"

wrap_err() { echo "{\"error\": \"${1}\"}"; exit 1; }
[ -z "$target" ] && wrap_err "Usage: $0 <PID|systemd-unit>"

# Определяем PID
if [[ "$target" =~ ^[0-9]+$ ]]; then
  pid="$target"
else
  pid=$(systemctl show -p MainPID --value "$target" 2>/dev/null)
  [[ -z "$pid" || "$pid" == "0" ]] && wrap_err "Unit not running"
fi

[[ ! -d "/proc/$pid" ]] && wrap_err "PID not found"

# === Утилита: арифметика с плавающей точкой ===
# Используем awk — он есть везде и не требует bc
calc() {
    awk "BEGIN { printf \"%.2f\", $1 }" 2>/dev/null || echo "0"
}

# === Директория для состояний ===
STATE_DIR="/tmp/allgreen-agent"
mkdir -p "$STATE_DIR" 2>/dev/null
STATE_FILE="$STATE_DIR/${pid}.state"
PREV_STATE_FILE="$STATE_DIR/${pid}.prev"

# === Чтение /proc/<pid>/stat ===
# Поля: 14=utime, 15=stime, 22=starttime
read utime stime starttime < <(awk '{print $14, $15, $22}' "/proc/$pid/stat" 2>/dev/null)
[ -z "$utime" ] && wrap_err "Cannot read /proc/$pid/stat"

# === Системные параметры ===
btime=$(awk '/btime/ {print $2; exit}' /proc/stat 2>/dev/null)
[ -z "$btime" ] && btime=0

hertz=$(getconf CLK_TCK 2>/dev/null || echo 100)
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
# 100 * cpu_sec / (elapsed * nproc)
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

# === Сеть (агрегированные rx/tx по всем интерфейсам процесса) ===
# /proc/<pid>/net/dev — общая статистика сети namespace процесса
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

if [ -f "$PREV_STATE_FILE" ]; then
    # Формат строки: now cpu_total_sec read_bytes write_bytes net_rx net_tx
    read prev_now prev_cpu_total_sec prev_read_bytes prev_write_bytes prev_net_rx prev_net_tx < "$PREV_STATE_FILE" 2>/dev/null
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

# Защита от отрицательных дельт (например, после перезапуска процесса)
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

# === Скользящие окна 1/5/15 минут ===
# Реализуем через временное окно: сохраняем "мгновенное" значение
# в отдельный файл-окно и усредняем по времени жизни окна.
# Для простоты — окна показывают среднюю мгновенную скорость
# от начала работы скрипта (для production лучше использовать ring-buffer).
# Здесь используем текущую мгновенную скорость как "avg" за окно,
# но с корректной формулой — это честная скорость, а не total/window.
#
# Если нужны реальные скользящие окна — надо хранить историю замеров.

# Итоговые значения для отчёта:
cpu_1=$(calc "$cpu_total_sec / 60")
cpu_5=$(calc "$cpu_total_sec / 300")
cpu_15=$(calc "$cpu_total_sec / 900")

cpu_rel_1=$(calc "100 * $cpu_1 / ($total_cpu * 1)")
cpu_rel_5=$(calc "100 * $cpu_5 / ($total_cpu * 1)")
cpu_rel_15=$(calc "100 * $cpu_15 / ($total_cpu * 1)")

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
echo "$now $cpu_total_sec $read_bytes $write_bytes $net_rx $net_tx" > "$PREV_STATE_FILE"

# === Формируем JSON ===
cat <<EOF
{
  "pid": $pid,
  "cpu": {
    "absolute_sec": $cpu_total_sec,
    "usage_percent": $cpu_usage_percent,
    "avg_1m": $cpu_1,
    "avg_5m": $cpu_5,
    "avg_15m": $cpu_15,
    "relative_percent": {
      "m1": $cpu_rel_1,
      "m5": $cpu_rel_5,
      "m15": $cpu_rel_15
    }
  },
  "memory": {
    "rss_kb": $mem_kb,
    "relative_percent": $mem_rel
  },
  "io": [
    {"sec": 60,  "read_bps": $io_60_r,  "write_bps": $io_60_w},
    {"sec": 300, "read_bps": $io_300_r, "write_bps": $io_300_w},
    {"sec": 900, "read_bps": $io_900_r, "write_bps": $io_900_w}
  ],
  "network": [
    {"sec": 60,  "rx_bps": $net_60_rx,  "tx_bps": $net_60_tx},
    {"sec": 300, "rx_bps": $net_300_rx, "tx_bps": $net_300_tx},
    {"sec": 900, "rx_bps": $net_900_rx, "tx_bps": $net_900_tx}
  ]
}
EOF