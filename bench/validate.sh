#!/usr/bin/env bash
set -euo pipefail

OUT="${1:-results}/validation"
REPEATS="${REPEATS:-3}"
IDLE="${IDLE:-60}"
CPUFREQ=/sys/devices/system/cpu/cpu0/cpufreq

mkdir -p "${OUT}"
rm -f "${OUT}"/idle_*.energy
echo 1500000 > "${CPUFREQ}/scaling_min_freq"
echo 1500000 > "${CPUFREQ}/scaling_max_freq"
for _ in $(seq 1 "${REPEATS}"); do
    python3 bench/energy.py -o "${OUT}/idle_b2b.energy" -- sleep "${IDLE}"
    python3 bench/energy.py --period 1000 -o "${OUT}/idle_1hz.energy" -- sleep "${IDLE}"
done
TIMEFORMAT='%R,%U,%S'
{ time python3 bench/energy.py -- sleep "${IDLE}" > /dev/null; } 2> "${OUT}/sampler.time"
echo 2400000 > "${CPUFREQ}/scaling_max_freq"
echo "Done: ${OUT}"
