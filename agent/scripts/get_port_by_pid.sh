#!/bin/bash

# PID сервиса
pid=$1

# Находим порт по PID с помощью команды ss и grep
port=$(ss -ntlp | grep -w "$pid" | grep -oP "(?<=:)(\d+)(?=\s)")

echo "Порт для PID $pid: $port"
