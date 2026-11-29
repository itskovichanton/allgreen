#!/bin/bash

# Получаем имя сервиса из JSON
service_name="$1"

# Получаем PID процесса, запущенного сервисом
service_pid=$(pgrep -o -f $service_name)
# Находим порт, используемый процессом с заданным PID
#port_from_pid=$(ss -lptn | awk -v pid="$service_pid" '$NF==pid {gsub(/\(|\)/,"",$4); print $4}')
port_from_pid=$(ss -lpnt | awk -v pid="$service_pid" '$NF==pid {gsub(/\(|\)/,"",$4); split($4, arr, ":"); print arr[2]}')
port_status=$(ss -lpnt | grep pid="$service_pid" | awk '{print $1}')
#port_from_pid=$(ss -lpnt | grep pid="$service_pid" | awk '{print $4}')
#port_from_pid=$(echo $port_from_pid | awk -F ':' '{print $2}')


# Получаем информацию о systemd сервисе
service_status=$(systemctl is-active $service_name)
#service_port=$(systemctl show $service_name | grep TCP_ADDRESS | awk -F '=' '{print $2}')
service_last_start=$(journalctl -u $service_name --no-pager -n 1 -o short-iso | awk '{print $1}')
service_last_start==$(echo -n "$service_last_start" | tr -d '\n')

# Проверяем, поднят ли порт


# Выводим информацию в виде словаря в поле "result"
echo -e "{\n\t\"result\": {\n\t\t\"$service_name\": {\n\t\t\t\"status\": \"$service_status\",\n\t\t\t\"port_status\": \"$port_status\",\n\t\t\t\"port_from_pid\": \"$port_from_pid\",\n\t\t\t\"pid\": \"$service_pid\",\n\t\t\t\"last_start\": \"$service_last_start\"\n\t\t}\n\t}\n}"
