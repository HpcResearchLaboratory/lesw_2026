#!/usr/bin/env bash
set -euo pipefail

LLAMA_CLI="${LLAMA_CLI:-./vendor/llama.cpp/build/bin/llama-cli}"
MODEL_DIR="${MODEL_DIR:-${HOME}/models}"
OUT="${1:-results}"
RUNS="${RUNS:-3}"
TEMP_MAX="${TEMP_MAX:-65}"
PROMPT="What is the answer to life the universe and everything?"
QUANTS=(q3_k_l q4_k_m q6_k q8_0)
THREADED=(q4_k_m q8_0)
FREQS=(1500000 1800000 2100000 2400000)
TOKENS=(16 80)
EVENTS="cpu-cycles,instructions,stalled-cycles-frontend,stalled-cycles-backend"
EVENTS+=",L1-dcache-load-misses,LLC-load-misses,task-clock"
CPUFREQ=/sys/devices/system/cpu/cpu0/cpufreq

llama() {
    CMD=("${LLAMA_CLI}" -m "${MODEL_DIR}/llama-3.2-1b-instruct-$1.gguf" -p "${PROMPT}"
        -n "$3" -t "$2" -c 512 -s 42 --ignore-eos --no-display-prompt --single-turn)
}

temp() { vcgencmd measure_temp | grep -o '[0-9.]*'; }

setfreq() {
    echo 1500000 > "${CPUFREQ}/scaling_min_freq"
    echo "$1" > "${CPUFREQ}/scaling_max_freq"
    echo "$1" > "${CPUFREQ}/scaling_min_freq"
}

cool() {
    setfreq 1500000
    while (( $(temp | cut -d. -f1) > TEMP_MAX )); do sleep 2; done
}

measure() {
    local quant=$1 threads=$2 freq=$3 tokens=$4 run=$5
    local tag="${quant}_t${threads}_$((freq / 1000))_n${tokens}_r${run}"
    [[ -s "${OUT}/runs/${tag}.energy" ]] && return
    cool
    setfreq "${freq}"
    sleep 1
    local before
    before=$(temp)
    rm -f "${OUT}/runs/${tag}.energy"
    llama "${quant}" "${threads}" "${tokens}"
    python3 bench/energy.py -o "${OUT}/runs/${tag}.energy" -- \
        taskset -c "0-$((threads - 1))" perf stat -x, -o "${OUT}/runs/${tag}.perf" -e "${EVENTS}" -- \
        "${CMD[@]}" > /dev/null 2>&1
    echo "${tag},${before},$(temp),$(vcgencmd get_throttled | cut -d= -f2)" >> "${OUT}/runs/thermal.csv"
    echo "  ${tag}"
}

profile() {
    local quant=$1 data="/tmp/$1.data"
    [[ -s "${OUT}/profile/${quant}.txt" ]] && return
    setfreq 2400000
    llama "${quant}" 1 80
    taskset -c 0 perf record -e cache-misses -o "${data}" -- "${CMD[@]}" > /dev/null 2>&1
    perf report -i "${data}" --sort=symbol --stdio --no-children 2>/dev/null \
        | awk '/^ +[0-9]/ && n++ < 20 { sub(/[ -]+$/, ""); print }' > "${OUT}/profile/${quant}.txt"
}

mkdir -p "${OUT}/runs" "${OUT}/profile"
[[ -s "${OUT}/runs/thermal.csv" ]] || echo "tag,temp_before_c,temp_after_c,throttled" > "${OUT}/runs/thermal.csv"
[[ -s "${OUT}/runs/env.txt" ]] || {
    echo "date: $(date -Iseconds)"
    echo "kernel: $(uname -r)"
    echo "llama.cpp: $(git -C vendor/llama.cpp describe --always --dirty)"
    echo "cpu_part: $(grep 'CPU part' /proc/cpuinfo | head -1 | awk '{print $NF}')"
    echo "governor: $(cat "${CPUFREQ}/scaling_governor")"
    echo "mem_total_kb: $(grep MemTotal /proc/meminfo | awk '{print $2}')"
    echo "throttled: $(vcgencmd get_throttled | cut -d= -f2)"
    echo "runs: ${RUNS}"
    echo "temp_max_c: ${TEMP_MAX}"
    echo "prompt: ${PROMPT}"
    llama QUANT THREADS TOKENS
    echo "llama: ${CMD[*]}"
    echo "events: ${EVENTS}"
} > "${OUT}/runs/env.txt"

for quant in "${QUANTS[@]}"; do
    echo "${quant}"
    llama "${quant}" 1 1
    "${CMD[@]}" > /dev/null 2>&1
    for run in $(seq 1 "${RUNS}"); do
        for freq in "${FREQS[@]}"; do
            for tokens in "${TOKENS[@]}"; do measure "${quant}" 1 "${freq}" "${tokens}" "${run}"; done
        done
        [[ " ${THREADED[*]} " == *" ${quant} "* ]] || continue
        for threads in 2 4; do
            for freq in "${FREQS[0]}" "${FREQS[-1]}"; do
                for tokens in "${TOKENS[@]}"; do measure "${quant}" "${threads}" "${freq}" "${tokens}" "${run}"; done
            done
        done
    done
    profile "${quant}"
done

echo 1500000 > "${CPUFREQ}/scaling_min_freq"
echo 2400000 > "${CPUFREQ}/scaling_max_freq"
echo "Done: ${OUT}"
