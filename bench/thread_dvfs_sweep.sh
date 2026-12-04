#!/usr/bin/env bash
set -euo pipefail

LLAMA_CLI="./vendor/llama.cpp/build/bin/llama-cli"
MODEL_DIR="${MODEL_DIR:-/home/phugen/models}"
OUTPUT_DIR="${1:-results/thread_dvfs_$(date +%Y%m%d_%H%M%S)}"
PROMPT="What is the answer to life the universe and everything?"
N_TOKENS=64
N_RUNS=3

MODELS=(
    "q4_k_m:llama-3.2-1b-instruct-q4_k_m.gguf"
    "q8_0:llama-3.2-1b-instruct-q8_0.gguf"
)

THREADS=(1 2 4)
FREQS=(1500000 2400000)

mkdir -p "${OUTPUT_DIR}"

{
    echo "date: $(date -Iseconds)"
    echo "kernel: $(uname -r)"
    echo "throttled: $(vcgencmd get_throttled | cut -d= -f2)"
    echo "temp_c: $(vcgencmd measure_temp | grep -oP '[\d.]+')"
} > "${OUTPUT_DIR}/env.txt"

for entry in "${MODELS[@]}"; do
    name="${entry%%:*}"
    file="${entry##*:}"
    model_path="${MODEL_DIR}/${file}"
    [ ! -f "${model_path}" ] && { echo "SKIP: ${file}"; continue; }

    for threads in "${THREADS[@]}"; do
        for freq in "${FREQS[@]}"; do
            freq_mhz=$((freq / 1000))
            tag="${name}_t${threads}_${freq_mhz}mhz"
            echo "Running: ${tag}"

            echo "${freq}" | tee /sys/devices/system/cpu/cpu0/cpufreq/scaling_max_freq > /dev/null
            echo "${freq}" | tee /sys/devices/system/cpu/cpu0/cpufreq/scaling_min_freq > /dev/null
            sleep 1

            perf stat -r "${N_RUNS}" \
                -e cpu-cycles,instructions,stalled-cycles-backend,cache-misses \
                -- "${LLAMA_CLI}" -m "${model_path}" \
                -p "${PROMPT}" -n "${N_TOKENS}" \
                -t "${threads}" --no-display-prompt --single-turn \
                > /dev/null 2> "${OUTPUT_DIR}/perf_${tag}.txt"

            echo "  done"
        done
    done
done

echo "2400000" | tee /sys/devices/system/cpu/cpu0/cpufreq/scaling_max_freq > /dev/null
echo "1500000" | tee /sys/devices/system/cpu/cpu0/cpufreq/scaling_min_freq > /dev/null

{
    echo "throttled_after: $(vcgencmd get_throttled | cut -d= -f2)"
    echo "temp_after_c: $(vcgencmd measure_temp | grep -oP '[\d.]+')"
} >> "${OUTPUT_DIR}/env.txt"

echo "Done. Results: ${OUTPUT_DIR}/"
ls "${OUTPUT_DIR}/"
