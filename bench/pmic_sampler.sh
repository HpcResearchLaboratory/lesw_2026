#!/usr/bin/env bash
# Continuously sample VDD_CORE power at ~2 Hz, output CSV
# Usage: ./pmic_sampler.sh <output_file> &
# Kill with: kill %1
set -euo pipefail
OUT="${1:-/tmp/pmic_samples.csv}"
echo "timestamp_ns,current_ua,voltage_uv" > "${OUT}"
while true; do
    ts=$(date +%s%N)
    reading=$(vcgencmd pmic_read_adc | grep VDD_CORE)
    current=$(echo "$reading" | grep "_A " | grep -oP '[\d.]+(?=A)')
    voltage=$(echo "$reading" | grep "_V " | grep -oP '[\d.]+(?=V)')
    if [ -n "$current" ] && [ -n "$voltage" ]; then
        cur_ua=$(echo "$current * 1000000" | bc | cut -d. -f1)
        vol_uv=$(echo "$voltage * 1000000" | bc | cut -d. -f1)
        echo "${ts},${cur_ua},${vol_uv}" >> "${OUT}"
    fi
    sleep 0.5
done
