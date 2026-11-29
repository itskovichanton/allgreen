#!/bin/bash

uptime | awk -F 'load average:' '{print $2}' | awk -F ',' '{print $2}' | tr -d ' ' | cut -d. -f1 >> cpu-stat