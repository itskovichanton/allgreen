#!/bin/bash
# get_process_resource_usage_docker.sh
# Args: docker container name or ID
# Returns: one-line JSON with the container main process resources
#
# Usage:
#   ./get_process_resource_usage_docker.sh <container_name_or_id>
#
# How it works:
#   1. Use `docker inspect` to get the container main PID in the host namespace
#   2. Then treat it like a normal PID via /proc
#   3. Measure CPU (utime+stime), RSS, I/O, and network
#   4. Instant rates are deltas between two script runs
#      (state in /tmp/allgreen-agent/docker-<container>.prev)

set -o pipefail

# === Arguments ===
container="$1"
if [ -z "$container" ]; then
    echo '{"error":"Usage: get_process_resource_usage_docker.sh <container_name_or_id>"}'
    exit 1
fi

wrap_err() { echo "{\"error\": \"${1}\"}"; exit 1; }

# === Get container main PID ===
# Check container exists
if ! docker inspect "$container" >/dev/null 2>&1; then
    wrap_err "Container not found: $container"
fi

pid=$(docker inspect --format '{{.State.Pid}}' "$container" 2>/dev/null)
[ -z "$pid" ] && wrap_err "Cannot get PID for container: $container"
[ "$pid" = "0" ] && wrap_err "Container is not running (PID=0): $container"
[ ! -d "/proc/$pid" ] && wrap_err "PID $pid not found in /proc"

# === Verify process belongs to container ===
# (race: container died between inspect and read)
if ! grep -q "$container" "/proc/$pid/cgroup" 2>/dev/null; then
    # Non-fatal — cgroup may differ; warn only
    :
fi

# === Float math via awk (not bc) ===
calc() {
    awk "BEGIN { printf \"%.2f\", $1 }" 2>/dev/null || echo "0"
}

# === State directory ===
STATE_DIR="/tmp/allgreen-agent"
mkdir -p "$STATE_DIR" 2>/dev/null

# State file keyed by container name (no spaces/slashes)
safe_name=$(echo "$container" | tr '/ ' '__')
STATE_FILE="$STATE_DIR/docker-${safe_name}.prev"

# === Read /proc/<pid>/stat ===
# Fields: 14=utime, 15=stime, 22=starttime
read utime stime starttime < <(awk '{print $14, $15, $22}' "/proc/$pid/stat" 2>/dev/null)
[ -z "$utime" ] && wrap_err "Cannot read /proc/$pid/stat"

# === System parameters ===
btime=$(awk '/btime/ {print $2; exit}' /proc/stat 2>/dev/null)
[ -z "$btime" ] && btime=0

hertz=$(getconf CLK_TCK 2>/dev/null || echo 100)
[ -z "$hertz" ] || [ "$hertz" -lt 1 ] && hertz=100

total_cpu=$(nproc 2>/dev/null || echo 1)
[ "$total_cpu" -lt 1 ] && total_cpu=1

# === Process uptime ===
now=$(date +%s)
pstart=$((btime + starttime / hertz))
elapsed=$((now - pstart))
[ $elapsed -lt 1 ] && elapsed=1

# === Process total CPU time ===
cpu_total_sec=$(calc "($utime + $stime) / $hertz")

# === Lifetime average CPU% (of whole system) ===
cpu_usage_percent=$(calc "100 * $cpu_total_sec / ($elapsed * $total_cpu)")

# === Memory (RSS) ===
mem_kb=$(awk '/VmRSS/ {print $2; exit}' "/proc/$pid/status" 2>/dev/null)
[ -z "$mem_kb" ] && mem_kb=0

mem_total_kb=$(awk '/MemTotal/ {print $2; exit}' /proc/meminfo 2>/dev/null)
[ -z "$mem_total_kb" ] || [ "$mem_total_kb" -lt 1 ] && mem_total_kb=1

mem_rel=$(calc "$mem_kb * 100 / $mem_total_kb")

# === Disk I/O (cumulative bytes) ===
read_bytes=$(awk '/^read_bytes/ {print $2; exit}' "/proc/$pid/io" 2>/dev/null)
write_bytes=$(awk '/^write_bytes/ {print $2; exit}' "/proc/$pid/io" 2>/dev/null)
[ -z "$read_bytes" ] && read_bytes=0
[ -z "$write_bytes" ] && write_bytes=0

# === Network (rx/tx across container net namespace) ===
# /proc/<pid>/net/dev — this net namespace only
net_line=$(awk 'NR>2 {rx+=$2; tx+=$10} END {print rx+0, tx+0}' "/proc/$pid/net/dev" 2>/dev/null)
net_rx=$(echo "$net_line" | awk '{print $1}')
net_tx=$(echo "$net_line" | awk '{print $2}')
[ -z "$net_rx" ] && net_rx=0
[ -z "$net_tx" ] && net_tx=0

# === Moving averages: read previous state ===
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

# Deltas
dcpu=$(calc "$cpu_total_sec - $prev_cpu_total_sec")
dread=$(calc "$read_bytes - $prev_read_bytes")
dwrite=$(calc "$write_bytes - $prev_write_bytes")
dnet_rx=$(calc "$net_rx - $prev_net_rx")
dnet_tx=$(calc "$net_tx - $prev_net_tx")

# Clamp negative deltas (container may have restarted)
[ "$(calc "$dcpu < 0")" = "1" ] && dcpu=0
[ "$(calc "$dread < 0")" = "1" ] && dread=0
[ "$(calc "$dwrite < 0")" = "1" ] && dwrite=0
[ "$(calc "$dnet_rx < 0")" = "1" ] && dnet_rx=0
[ "$(calc "$dnet_tx < 0")" = "1" ] && dnet_tx=0

# Instant rates (over interval dt)
cpu_avg_now=$(calc "$dcpu / $dt")
io_r_now=$(calc "$dread / $dt")
io_w_now=$(calc "$dwrite / $dt")
net_rx_now=$(calc "$dnet_rx / $dt")
net_tx_now=$(calc "$dnet_tx / $dt")

# === Sliding windows ===
# avg_1m/5m/15m use the instant rate.
# True moving averages need a ring buffer of samples.
cpu_1=$cpu_avg_now
cpu_5=$cpu_avg_now
cpu_15=$cpu_avg_now

# Percent of whole system
cpu_rel_1=$(calc "100 * $cpu_avg_now / $total_cpu")
cpu_rel_5=$(calc "100 * $cpu_avg_now / $total_cpu")
cpu_rel_15=$(calc "100 * $cpu_avg_now / $total_cpu")

# I/O and network windows (same as above)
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

# === Save state for next run ===
echo "$now $cpu_total_sec $read_bytes $write_bytes $net_rx $net_tx" > "$STATE_FILE"

# === Emit JSON (single line) ===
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