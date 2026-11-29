#!/bin/bash

# PID and cmdline of the top CPU process
read PID COMMAND <<< $(top -b -n 1 | awk 'NR==8 {print $1, substr($0, index($0,$12))}' | sort -k2 -nr | head -n 1)
#$COMMAND = $(ps uax | awk -v pid=$PID '$2 == pid {print $0}')
COMMAND=$(ps uax | awk -v pid=$PID '$2 == pid {print $0}')

# JSON output
echo "{\"pid\": $PID, \"cmd\": \"$COMMAND\"}"
