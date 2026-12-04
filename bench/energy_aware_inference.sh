#!/usr/bin/env bash
set -euo pipefail

LLAMA_CLI="${LLAMA_CLI:-./vendor/llama.cpp/build/bin/llama-cli}"
MODEL="$1"
shift

CALIBRATION_TOKENS=16
STALL_THRESHOLD_HIGH=50
STALL_THRESHOLD_MED=35

echo "[energy-aware] Calibrating with ${CALIBRATION_TOKENS} tokens..."

calibration=$(taskset -c 0 perf stat \
    -e cpu-cycles,stalled-cycles-backend \
    -- "${LLAMA_CLI}" -m "${MODEL}" \
    -p "Hello" -n "${CALIBRATION_TOKENS}" -t 1 \
    --no-display-prompt --single-turn \
    2>&1)

cycles=$(echo "${calibration}" | grep "cpu-cycles" | awk '{print $1}' | tr -d ',')
stalls=$(echo "${calibration}" | grep "stalled-cycles-backend" | awk '{print $1}' | tr -d ',')

if [ -z "${cycles}" ] || [ "${cycles}" -eq 0 ]; then
    echo "[energy-aware] Calibration failed, using default frequency"
    exec taskset -c 0 "${LLAMA_CLI}" -m "${MODEL}" "$@"
fi

stall_pct=$((stalls * 100 / cycles))
echo "[energy-aware] Backend stalls: ${stall_pct}%"

if [ "${stall_pct}" -gt "${STALL_THRESHOLD_HIGH}" ]; then
    freq=1500000
    echo "[energy-aware] Memory-bound workload → 1.5 GHz (energy-optimal)"
elif [ "${stall_pct}" -gt "${STALL_THRESHOLD_MED}" ]; then
    freq=1800000
    echo "[energy-aware] Moderately memory-bound → 1.8 GHz"
else
    freq=2400000
    echo "[energy-aware] Compute-bound workload → 2.4 GHz (throughput-optimal)"
fi

echo "${freq}" | sudo tee /sys/devices/system/cpu/cpu0/cpufreq/scaling_max_freq > /dev/null
echo "${freq}" | sudo tee /sys/devices/system/cpu/cpu0/cpufreq/scaling_min_freq > /dev/null

echo "[energy-aware] Running inference..."
taskset -c 0 "${LLAMA_CLI}" -m "${MODEL}" "$@"

echo "2400000" | sudo tee /sys/devices/system/cpu/cpu0/cpufreq/scaling_max_freq > /dev/null
echo "1500000" | sudo tee /sys/devices/system/cpu/cpu0/cpufreq/scaling_min_freq > /dev/null
