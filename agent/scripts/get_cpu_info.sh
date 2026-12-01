#!/usr/bin/env bash

# ============================
#  RAM
# ============================

mem_total=$(awk '/MemTotal/ {print $2}' /proc/meminfo)
mem_available=$(awk '/MemAvailable/ {print $2}' /proc/meminfo)
swap_total=$(awk '/SwapTotal/ {print $2}' /proc/meminfo)
swap_free=$(awk '/SwapFree/ {print $2}' /proc/meminfo)

# ============================
#  I/O / DISKS
# ============================

# Average iowait from /proc/stat
iowait=$(awk '/cpu / {print $6}' /proc/stat)

# Read/write across all disks
disk_read=$(awk '/read_bytes/ {sum+=$3} END{print sum+0}' /proc/diskstats)
disk_write=$(awk '/write_bytes/ {sum+=$7} END{print sum+0}' /proc/diskstats)

# ============================
#  NETWORK
# ============================

net_rx=$(awk 'NR>2{sum+=$2} END{print sum+0}' /proc/net/dev)
net_tx=$(awk 'NR>2{sum+=$10} END{print sum+0}' /proc/net/dev)

# ============================
#  CPU CONTEXT SWITCH + STEAL
# ============================

ctxt=$(awk '/ctxt/ {print $2}' /proc/stat)
cpu_steal=$(awk '/cpu / {print $9}' /proc/stat)
cpu_guest=$(awk '/cpu / {print $10}' /proc/stat)


# ============================
#  CORE METRICS (unchanged)
# ============================

uptime_seconds=$(awk '{print int($1)}' /proc/uptime)
read load1 load5 load15 _ < /proc/loadavg
cpu_cores=$(nproc)
cpu_model=$(grep -m1 "model name" /proc/cpuinfo | cut -d: -f2 | sed 's/^ //')
if [ -z "$cpu_model" ]; then
    cpu_model=$(uname -m)
fi
process_count=$(ps -e --no-headers | wc -l | tr -d '[:space:]')

cpu_temp_sys="unknown"
if [ -f /sys/class/thermal/thermal_zone0/temp ]; then
    cpu_temp_sys=$(awk '{printf "%.1f", $1/1000}' /sys/class/thermal/thermal_zone0/temp)
fi

load_per_core=$(awk -v l="$load1" -v c="$cpu_cores" 'BEGIN { printf "%.2f", l/c }')

cpu_freq_current="unknown"
if [ -f /sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq ]; then
    cpu_freq_current=$(awk '{printf "%.0f", $1/1000}' /sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq)
fi

cpu_freq_max="unknown"
if [ -f /sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq ]; then
    cpu_freq_max=$(awk '{printf "%.0f", $1/1000}' /sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq)
fi

cpu_throttled="unknown"
if [ -f /sys/devices/system/cpu/cpu0/thermal_throttle/core_throttle_count ]; then
    cpu_throttled=$(cat /sys/devices/system/cpu/cpu0/thermal_throttle/core_throttle_count)
fi

total_irq=$(awk '{sum=0; for(i=2;i<=NF;i++) sum+=$i} END{print sum+0}' /proc/interrupts 2>/dev/null || true)
total_softirq=$(awk 'NR>1{sum=0; for(i=2;i<=NF;i++) sum+=$i} END{print sum+0}' /proc/softirqs 2>/dev/null || true)
total_irq=${total_irq:-0}
total_softirq=${total_softirq:-0}

state="unknown"
if (( $(echo "$load_per_core < 0.3" | bc -l) )); then
    state="relaxed"
elif (( $(echo "$load_per_core < 0.7" | bc -l) )); then
    state="normal"
elif (( $(echo "$load_per_core < 1.0" | bc -l) )); then
    state="heavy"
elif (( $(echo "$load_per_core < 1.5" | bc -l) )); then
    state="almost_stalling"
else
    state="critical"
fi

# ============================
#  JSON
# ============================

jq -n \
  --arg cpu_model "$cpu_model" \
  --arg cpu_temp "$cpu_temp_sys" \
  --arg cpu_freq_current "$cpu_freq_current" \
  --arg cpu_freq_max "$cpu_freq_max" \
  --arg cpu_throttled "$cpu_throttled" \
  --arg system_state "$state" \
  --argjson cpu_cores "$cpu_cores" \
  --argjson load1 "$load1" \
  --argjson load5 "$load5" \
  --argjson load15 "$load15" \
  --argjson load_per_core "$load_per_core" \
  --argjson uptime_seconds "$uptime_seconds" \
  --argjson process_count "$process_count" \
  --argjson total_irq "$total_irq" \
  --argjson total_softirq "$total_softirq" \
  --argjson mem_total "$mem_total" \
  --argjson mem_available "$mem_available" \
  --argjson swap_total "$swap_total" \
  --argjson swap_free "$swap_free" \
  --argjson disk_read "$disk_read" \
  --argjson disk_write "$disk_write" \
  --argjson iowait "$iowait" \
  --argjson net_rx "$net_rx" \
  --argjson net_tx "$net_tx" \
  --argjson ctxt "$ctxt" \
  --argjson cpu_steal "$cpu_steal" \
  --argjson cpu_guest "$cpu_guest" \
'
{
  cpu_model: $cpu_model,                       
  cpu_cores: $cpu_cores,                       
  load_average: {
    "1min": $load1,
    "5min": $load5,
    "15min": $load15
  },
  load_per_core: $load_per_core,              
  uptime_seconds: $uptime_seconds,             
  process_count: $process_count,               
  cpu_temperature_celsius: $cpu_temp,          
  cpu_frequency: {
    current_mhz: $cpu_freq_current,
    max_mhz: $cpu_freq_max
  },
  cpu_throttling_count: $cpu_throttled,        
  interrupts: {
    irq_total: $total_irq,
    softirq_total: $total_softirq
  },
  memory: {
    mem_total_kb: $mem_total,
    mem_available_kb: $mem_available,
    swap_total_kb: $swap_total,
    swap_free_kb: $swap_free
  },
  disk_io: {
    read_bytes: $disk_read,
    write_bytes: $disk_write,
    iowait_ticks: $iowait
  },
  network: {
    rx_bytes: $net_rx,
    tx_bytes: $net_tx
  },
  cpu_extended: {
    context_switches: $ctxt,
    steal_time: $cpu_steal,
    guest_time: $cpu_guest
  },
  system_state: $system_state
}
'
