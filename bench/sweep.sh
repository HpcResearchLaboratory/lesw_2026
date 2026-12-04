#!/usr/bin/env bash
set -euo pipefail

LLAMA_CLI="./vendor/llama.cpp/build/bin/llama-cli"
MODEL_DIR="${HOME}/models"
OUTPUT_DIR="${1:-results/$(date +%Y%m%d_%H%M%S)}"

PROMPT="What is the answer to life the universe and everything?"
N_SHORT=16
N_LONG=80
N_RUNS=5

MODELS=(
    "q3_k_l:llama-3.2-1b-instruct-q3_k_l.gguf"
    "q4_k_m:llama-3.2-1b-instruct-q4_k_m.gguf"
    "q6_k:llama-3.2-1b-instruct-q6_k.gguf"
    "q8_0:llama-3.2-1b-instruct-q8_0.gguf"
)

PERF_EVENTS="cpu-cycles,instructions"
PERF_EVENTS+=",L1-dcache-loads,L1-dcache-load-misses"
PERF_EVENTS+=",LLC-loads,LLC-load-misses"
PERF_EVENTS+=",dTLB-loads,dTLB-load-misses"
PERF_EVENTS+=",stalled-cycles-frontend,stalled-cycles-backend"
PERF_EVENTS+=",branch-misses,page-faults"

mkdir -p "${OUTPUT_DIR}"

{
    echo "date: $(date -Iseconds)"
    echo "kernel: $(uname -r)"
    echo "cpu_part: $(grep 'CPU part' /proc/cpuinfo | head -1 | awk '{print $NF}')"
    echo "cpu_freq_governor: $(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor)"
    echo "cpu_freq_khz: $(cat /sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_cur_freq)"
    echo "perf_paranoid: $(cat /proc/sys/kernel/perf_event_paranoid)"
    echo "mem_total_kb: $(grep MemTotal /proc/meminfo | awk '{print $2}')"
    echo "mem_available_kb: $(grep MemAvailable /proc/meminfo | awk '{print $2}')"
    echo "throttled: $(vcgencmd get_throttled | cut -d= -f2)"
    echo "temp_c: $(vcgencmd measure_temp | grep -oP '[\d.]+')"
    echo "n_short: ${N_SHORT}"
    echo "n_long: ${N_LONG}"
    echo "n_runs: ${N_RUNS}"
    echo "prompt: ${PROMPT}"
} > "${OUTPUT_DIR}/env.txt"

echo "Environment saved"

echo "Measuring idle power (10s)..."
{
    for _ in $(seq 1 5); do
        sleep 2
        vcgencmd pmic_read_adc | grep "VDD_CORE"
    done
} > "${OUTPUT_DIR}/idle_pmic.txt"

for entry in "${MODELS[@]}"; do
    name="${entry%%:*}"
    file="${entry##*:}"
    model_path="${MODEL_DIR}/${file}"
    [ ! -f "${model_path}" ] && { echo "SKIP: ${file}"; continue; }

    for ntokens in "${N_SHORT}" "${N_LONG}"; do
        tag="${name}_n${ntokens}"
        echo "Running: ${tag} (${N_RUNS} runs)"

        taskset -c 0 perf stat -r "${N_RUNS}" \
            -e "${PERF_EVENTS}" \
            -- "${LLAMA_CLI}" -m "${model_path}" \
            -p "${PROMPT}" -n "${ntokens}" \
            -t 1 --no-display-prompt --single-turn \
            > /dev/null 2> "${OUTPUT_DIR}/perf_${tag}.txt"

        pmic_before=$(vcgencmd pmic_read_adc | grep "VDD_CORE")
        taskset -c 0 "${LLAMA_CLI}" -m "${model_path}" \
            -p "${PROMPT}" -n "${ntokens}" \
            -t 1 --no-display-prompt --single-turn \
            > /dev/null 2>&1
        pmic_after=$(vcgencmd pmic_read_adc | grep "VDD_CORE")
        {
            echo "before: ${pmic_before}"
            echo "after: ${pmic_after}"
        } > "${OUTPUT_DIR}/pmic_${tag}.txt"

        echo "  ${tag} done"
    done
done

echo "Recording per-function cache misses (Q4_K_M)..."
taskset -c 0 perf record -e cache-misses \
    -o "${OUTPUT_DIR}/perf_record_q4km.data" \
    -- "${LLAMA_CLI}" -m "${MODEL_DIR}/llama-3.2-1b-instruct-q4_k_m.gguf" \
    -p "${PROMPT}" -n "${N_LONG}" -t 1 --no-display-prompt --single-turn \
    > /dev/null 2>&1

perf report -i "${OUTPUT_DIR}/perf_record_q4km.data" \
    --sort=symbol --stdio --no-children 2>/dev/null \
    | grep -E "^\s+[0-9]" | head -20 \
    > "${OUTPUT_DIR}/perf_record_q4km.txt"

{
    echo "throttled_after: $(vcgencmd get_throttled | cut -d= -f2)"
    echo "temp_after_c: $(vcgencmd measure_temp | grep -oP '[\d.]+')"
} >> "${OUTPUT_DIR}/env.txt"

echo ""
echo "Done. Results: ${OUTPUT_DIR}/"
ls "${OUTPUT_DIR}/"
