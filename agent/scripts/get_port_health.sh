#!/usr/bin/env bash

PORT="$1"
if [ -z "$PORT" ]; then
    echo '{"error":"port not provided"}'
    exit 1
fi

LISTEN=$(ss -ltn sport = :"$PORT" | grep -q LISTEN && echo true || echo false)

PID=$(ss -ltnp sport = :"$PORT" | awk -F 'pid=' 'NF>1 {print $2}' | cut -d',' -f1 | head -n1)
[ -z "$PID" ] && PID=null

if [ "$PID" != "null" ]; then
    # Отдельные -o с пустым заголовком (=): формат %cpu=%,%mem=%
    # заставляет ps напечатать строку заголовка, и она попадает в значения.
    CPU=$(ps -p "$PID" -o %cpu= | awk '{print $1}')
    MEM=$(ps -p "$PID" -o %mem= | awk '{print $1}')
    CMD=$(ps -p "$PID" -o cmd= | sed 's/^[[:space:]]*//')
else
    CPU=null
    MEM=null
    CMD=null
fi

TOTAL_CONN=$(ss -tn sport = :"$PORT" | tail -n +2 | wc -l)

STATE_JSON=$(
    ss -tan sport = :"$PORT" \
    | awk 'NR>1 {print $1}' \
    | sort | uniq -c \
    | awk '{printf "\"%s\":%s,", $2, $1}' \
    | sed 's/,$//'
)
[ -z "$STATE_JSON" ] && STATE_JSON=""

LAT=$( (time bash -c "echo > /dev/tcp/127.0.0.1/$PORT") 2>&1 \
       | awk '/real/ {print $2}' \
       | sed 's/0m//' )
[ -z "$LAT" ] && LAT=null

# ---------- TRAFFIC via nftables or iptables ----------

TRAFFIC_IN=0
TRAFFIC_OUT=0

if command -v nft >/dev/null 2>&1; then
    NFT_TABLE="monitor_port_$PORT"
    nft list table inet "$NFT_TABLE" >/dev/null 2>&1 || {
        nft add table inet "$NFT_TABLE" 2>/dev/null
        nft add chain inet "$NFT_TABLE" input  "{ type filter hook prerouting priority 0 ; }" 2>/dev/null
        nft add chain inet "$NFT_TABLE" output "{ type filter hook postrouting priority 0 ; }" 2>/dev/null
        nft add rule inet "$NFT_TABLE" input  tcp dport "$PORT" counter 2>/dev/null
        nft add rule inet "$NFT_TABLE" output tcp sport "$PORT" counter 2>/dev/null
    }

    TRAFFIC_IN=$(nft -a list table inet "$NFT_TABLE" 2>/dev/null | awk "/dport $PORT/ && /counter/ {print \$NF}" | tr -d ')')
    TRAFFIC_OUT=$(nft -a list table inet "$NFT_TABLE" 2>/dev/null | awk "/sport $PORT/ && /counter/ {print \$NF}" | tr -d ')')

elif command -v iptables >/dev/null 2>&1; then
    # PORT_$PORT_IN — это $PORT_ и $PORT_IN, а не PORT_<port>_IN.
    # Обе цепочки получали имя PORT_, и второй iptables -N писал
    # «Chain already exists» в stderr.
    CHAIN_IN="PORT_${PORT}_IN"
    CHAIN_OUT="PORT_${PORT}_OUT"

    iptables -L "$CHAIN_IN" -n >/dev/null 2>&1 || {
        iptables -N "$CHAIN_IN" 2>/dev/null
        iptables -A INPUT -p tcp --dport "$PORT" -j "$CHAIN_IN" 2>/dev/null
    }
    iptables -L "$CHAIN_OUT" -n >/dev/null 2>&1 || {
        iptables -N "$CHAIN_OUT" 2>/dev/null
        iptables -A OUTPUT -p tcp --sport "$PORT" -j "$CHAIN_OUT" 2>/dev/null
    }

    TRAFFIC_IN=$(iptables -L "$CHAIN_IN" -v -n 2>/dev/null | awk '/tcp/ {print $2; exit}')
    TRAFFIC_OUT=$(iptables -L "$CHAIN_OUT" -v -n 2>/dev/null | awk '/tcp/ {print $2; exit}')
else
    TRAFFIC_IN=null
    TRAFFIC_OUT=null
fi

[ -z "$TRAFFIC_IN" ] && TRAFFIC_IN=0
[ -z "$TRAFFIC_OUT" ] && TRAFFIC_OUT=0

jq -n \
  --arg port "$PORT" \
  --arg listen "$LISTEN" \
  --arg pid "$PID" \
  --arg cmd "$CMD" \
  --arg cpu "$CPU" \
  --arg mem "$MEM" \
  --arg total_conn "$TOTAL_CONN" \
  --arg latency "$LAT" \
  --arg in_b "$TRAFFIC_IN" \
  --arg out_b "$TRAFFIC_OUT" \
  --argjson states "{${STATE_JSON}}" \
  '{result:{
    port: ($port|.),
    listening: ($listen == "true"),
    process_pid: ($pid|if . == "null" then null else . end),
    process_cmd: ($cmd|if . == "null" then null else . end),
    cpu_percent: ($cpu|if . == "null" then null else . end),
    mem_percent: ($mem|if . == "null" then null else . end),
    total_connections: ($total_conn|.),
    connections_by_state: $states,
    latency_seconds: ($latency|if . == "null" then null else . end),
    traffic_bytes_in: ($in_b|if . == "null" then null else . end),
    traffic_bytes_out: ($out_b|if . == "null" then null else . end)
}}'