#!/bin/bash

# RAM
total_ram=$(free -k | grep Mem | awk '{print $2}')
free_ram=$(free -k | grep Mem | awk '{print $4}')
used_ram=$((total_ram - free_ram))

# Disk - root filesystem
total_disk=$(df -k / | grep / | awk '{print $2}')
free_disk=$(df -k / | grep / | awk '{print $4}')
used_disk=$((total_disk - free_disk))

# Disk - /tmp
if [ -d "/tmp" ]; then
    total_tmp=$(df -k /tmp 2>/dev/null | grep /tmp | awk '{print $2}')
    free_tmp=$(df -k /tmp 2>/dev/null | grep /tmp | awk '{print $4}')
    used_tmp=$((total_tmp - free_tmp))
else
    total_tmp=0
    free_tmp=0
    used_tmp=0
fi

# CPU
ETCD_PORT=2379

# Fetch data
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cpu_full_info=$(bash "$SCRIPT_DIR/get_cpu_info.sh" 2>/dev/null || echo '{"error": "failed to get cpu info"}')
guttlers=$(bash "$SCRIPT_DIR/get_guttlers.sh" 2>/dev/null || echo '[]')

# Ensure valid JSON
if ! echo "$cpu_full_info" | jq -e . >/dev/null 2>&1; then
    cpu_full_info='{"error": "invalid cpu info"}'
fi

if ! echo "$guttlers" | jq -e . >/dev/null 2>&1; then
    guttlers='[]'
fi

# Build JSON
cat <<EOF
{
    "result": {
        "guttlers": $guttlers,
        "etcd_port": $ETCD_PORT,
        "ram": {
            "total": $total_ram,
            "available": $free_ram,
            "used": $used_ram
        },
        "disk": {
            "total": $total_disk,
            "available": $free_disk,
            "used": $used_disk
        },
        "cpu": {
            "full_info": $cpu_full_info
        }
    }
}
EOF