#!/bin/bash

# Service PID
pid=$1

# Find port by PID via ss and grep
port=$(ss -ntlp | grep -w "$pid" | grep -oP "(?<=:)(\d+)(?=\s)")

echo "Port for PID $pid: $port"
