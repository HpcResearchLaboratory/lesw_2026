#!/usr/bin/env bash
set -euo pipefail

LLAMA_CLI="./vendor/llama.cpp/build/bin/llama-cli"
MODEL_DIR="${MODEL_DIR:-/home/phugen/models}"
OUTPUT_DIR="${1:-results/dvfs_$(date +%Y%m%d_%H%M%S)}"
PROMPT="What is the answer to life the universe and everything?"
N_TOKENS=64

MODELS=(
    "q4_k_m:llama-3.2-1b-instruct-q4_k_m.gguf"
    "q8_0:llama-3.2-1b-instruct-q8_0.gguf"
)

FREQS=(1500000 1800000 2100000 2400000)

mkdir -p "${OUTPUT_DIR}"

{
    echo "date: $(date -Iseconds)"
    echo "kernel: $(uname -r)"
    echo "governor: $(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor)"
    echo "throttled: $(vcgencmd get_throttled | cut -d= -f2)"
    echo "temp_c: $(vcgencmd measure_temp | grep -oP '[\d.]+')"
} > "${OUTPUT_DIR}/env.txt"

for entry in "${MODELS[@]}"; do
    name="${entry%%:*}"
    file="${entry##*:}"
    model_path="${MODEL_DIR}/${file}"
    [ ! -f "${model_path}" ] && { echo "SKIP: ${file}"; continue; }

    for freq in "${FREQS[@]}"; do
        freq_mhz=$((freq / 1000))
        tag="${name}_${freq_mhz}mhz"
        echo "Running: ${tag}"

        echo "${freq}" | sudo tee /sys/devices/system/cpu/cpu0/cpufreq/scaling_max_freq > /dev/null
        echo "${freq}" | sudo tee /sys/devices/system/cpu/cpu0/cpufreq/scaling_min_freq > /dev/null
        sleep 1

        pmic_before=$(vcgencmd pmic_read_adc | grep "VDD_CORE_A\|VDD_CORE_V")

        taskset -c 0 perf stat -r 3 \
            -e cpu-cycles,instructions,stalled-cycles-backend,cache-misses \
            -- "${LLAMA_CLI}" -m "${model_path}" \
            -p "${PROMPT}" -n "${N_TOKENS}" \
            -t 1 --no-display-prompt --single-turn \
            > /dev/null 2> "${OUTPUT_DIR}/perf_${tag}.txt"

        pmic_after=$(vcgencmd pmic_read_adc | grep "VDD_CORE_A\|VDD_CORE_V")

        {
            echo "before: ${pmic_before}"
            echo "after: ${pmic_after}"
        } > "${OUTPUT_DIR}/pmic_${tag}.txt"

        echo "  ${tag} done"
    done
done

echo "2400000" | sudo tee /sys/devices/system/cpu/cpu0/cpufreq/scaling_max_freq > /dev/null
echo "1500000" | sudo tee /sys/devices/system/cpu/cpu0/cpufreq/scaling_min_freq > /dev/null

{
    echo "throttled_after: $(vcgencmd get_throttled | cut -d= -f2)"
    echo "temp_after_c: $(vcgencmd measure_temp | grep -oP '[\d.]+')"
} >> "${OUTPUT_DIR}/env.txt"

echo "Done. Results: ${OUTPUT_DIR}/"
ls "${OUTPUT_DIR}/"
