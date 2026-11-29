#!/bin/bash

# Header
echo "CPU load over the last 10 minutes (%)"

# Loop: CPU load each minute
for i in {1..10}; do
    # 1-minute CPU load average
    cpu_load=$(top -bn1 | grep "Cpu(s)" | sed "s/.*, *\([0-9.]*\)%* id.*/\1/" | awk '{print 100 - $1}')
    
    # Print minute index and CPU load
    echo "Minute $i: $cpu_load%"
    
    # Wait 60 seconds
    sleep 30
done
