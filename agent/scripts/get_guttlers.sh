#!/bin/bash

# Скрипт для определения самых ресурсоемких приложений
# Выводит ТОЛЬКО JSON

{
# CPU - топ процессов по использованию CPU
cpu_top=$(ps aux --sort=-%cpu | awk 'NR<=11 {if(NR>1) print $0}' | head -10 | jq -R -s -c '
  split("\n") |
  map(select(length > 0)) |
  map(gsub("\\s+"; " "; "g") | split(" ")) |
  map({
    "user": .[0],
    "pid": .[1]|tonumber,
    "cpu_percent": .[2]|tonumber,
    "mem_percent": .[3]|tonumber,
    "command": (.[10:] | join(" "))
  })
')

# Memory - топ процессов по использованию памяти
mem_top=$(ps aux --sort=-%mem | awk 'NR<=11 {if(NR>1) print $0}' | head -10 | jq -R -s -c '
  split("\n") |
  map(select(length > 0)) |
  map(gsub("\\s+"; " "; "g") | split(" ")) |
  map({
    "user": .[0],
    "pid": .[1]|tonumber,
    "cpu_percent": .[2]|tonumber,
    "mem_percent": .[3]|tonumber,
    "command": (.[10:] | join(" "))
  })
')

# Disk I/O - процессы с наибольшей активностью диска
disk_top=$(
  if [ -d "/proc" ]; then
    for pid in $(find /proc -maxdepth 1 -name '[0-9]*' -type d 2>/dev/null | xargs -n1 basename | sort -n | tail -50); do
      if [ -f "/proc/$pid/io" ] 2>/dev/null; then
        read_bytes=$(grep "^read_bytes" "/proc/$pid/io" 2>/dev/null | awk '{print $2}')
        write_bytes=$(grep "^write_bytes" "/proc/$pid/io" 2>/dev/null | awk '{print $2}')
        if [ -n "$read_bytes" ] && [ -n "$write_bytes" ]; then
          total=$((read_bytes + write_bytes))
          if [ $total -gt 0 ]; then
            cmd=$(cat "/proc/$pid/comm" 2>/dev/null || echo "unknown")
            echo "$total $pid $cmd"
          fi
        fi
      fi
    done | sort -rn | head -10 | while read total pid cmd; do
      echo "{\"pid\":$pid,\"total_bytes\":$total,\"command\":\"$cmd\"}"
    done | jq -s '.'
  else
    echo '[]'
  fi
)

# Network - процессы с наибольшим количеством соединений
network_top=$(
  if command -v ss >/dev/null 2>&1; then
    ss -tunap 2>/dev/null | awk '$1 == "tcp" || $1 == "udp" {print $7}' | \
    grep -o "pid=[0-9]*" | cut -d= -f2 | sort | uniq -c | sort -rn | head -10 2>/dev/null | \
    while read count pid; do
      if [ -n "$pid" ]; then
        cmd=$(ps -p "$pid" -o comm= 2>/dev/null || echo "unknown")
        echo "{\"pid\":$pid,\"connections\":$count,\"command\":\"$cmd\"}"
      fi
    done | jq -s '.'
  else
    echo '[]'
  fi
)

# Получаем системную информацию
cpu_cores=$(nproc 2>/dev/null || echo "null")
mem_total=$(free -m 2>/dev/null | awk '/^Mem:/ {print $2}' || echo "null")
mem_used=$(free -m 2>/dev/null | awk '/^Mem:/ {print $3}' || echo "null")

# Сборка финального JSON
jq -n \
  --arg timestamp "$(date -Iseconds)" \
  --arg hostname "$(hostname)" \
  --arg uptime "$(uptime -p | sed 's/up //' 2>/dev/null || echo "unknown")" \
  --arg load_avg "$(uptime | awk -F'load average:' '{print $2}' | xargs 2>/dev/null || echo "unknown")" \
  --argjson cpu_cores "$cpu_cores" \
  --argjson mem_total "$mem_total" \
  --argjson mem_used "$mem_used" \
  --argjson cpu "$cpu_top" \
  --argjson mem "$mem_top" \
  --argjson disk "$disk_top" \
  --argjson net "$network_top" \
'
{
  "timestamp": $timestamp,
  "hostname": $hostname,
  "system": {
    "uptime": $uptime,
    "load_average": $load_avg,
    "cpu_cores": $cpu_cores,
    "memory_mb": {
      "total": $mem_total,
      "used": $mem_used
    }
  },
  "top_cpu": $cpu,
  "top_memory": $mem,
  "top_disk": $disk,
  "top_network": $net,
  "summary": {
    "most_cpu_intensive": (if $cpu[0] then $cpu[0].command else "none" end),
    "most_memory_intensive": (if $mem[0] then $mem[0].command else "none" end),
    "most_disk_intensive": (if $disk[0] then $disk[0].command else "none" end),
    "most_network_intensive": (if $net[0] then $net[0].command else "none" end)
  }
}
'

} 2>/dev/null