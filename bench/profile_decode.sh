#!/usr/bin/env bash
# Profile llama.cpp decode loop on RPi 5 using perf stat
# Usage: ./profile_decode.sh <model.gguf> [n_tokens]
#
# Prerequisites:
#   - llama.cpp built with cmake (llama-cli binary)
#   - perf_event_paranoid <= 1 (echo 1 | sudo tee /proc/sys/kernel/perf_event_paranoid)
#   - CPU governor set to performance (echo performance | sudo tee /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor)

set -euo pipefail

MODEL="${1:?Usage: $0 <model.gguf> [n_tokens]}"
N_TOKENS="${2:-128}"
LLAMA_CLI="../vendor/llama.cpp/build/bin/llama-cli"
PROMPT="Explain what Data-Oriented Design is in one paragraph."

echo "=== LESW 2026 — ggml Profiling ==="
echo "Model: $MODEL"
echo "Tokens: $N_TOKENS"
echo "Date: $(date -Iseconds)"
echo ""

# Check prerequisites
if [ ! -f "$LLAMA_CLI" ]; then
    echo "ERROR: llama-cli not found at $LLAMA_CLI"
    echo "Build with: cd vendor/llama.cpp && cmake -B build && cmake --build build"
    exit 1
fi

# Pin to core 0, single thread
TASKSET="taskset -c 0"

# 1. Basic perf stat — cache misses, instructions, cycles
echo "--- Phase 1: perf stat (hardware counters) ---"
$TASKSET perf stat \
    -e cpu-cycles,instructions,cache-references,cache-misses,branch-instructions,branch-misses \
    -- "$LLAMA_CLI" \
    -m "$MODEL" \
    -p "$PROMPT" \
    -n "$N_TOKENS" \
    -t 1 \
    --no-display-prompt \
    2>&1 | tee "perf_stat_$(basename "$MODEL" .gguf).txt"

echo ""

# 2. PMIC energy reading (RPi 5 only)
echo "--- Phase 2: PMIC energy snapshot ---"
if command -v vcgencmd &>/dev/null; then
    echo "Before inference:"
    vcgencmd pmic_read_adc

    START_TIME=$(date +%s%N)
    $TASKSET "$LLAMA_CLI" \
        -m "$MODEL" \
        -p "$PROMPT" \
        -n "$N_TOKENS" \
        -t 1 \
        --no-display-prompt \
        > /dev/null 2>&1
    END_TIME=$(date +%s%N)

    echo "After inference:"
    vcgencmd pmic_read_adc

    ELAPSED_MS=$(( (END_TIME - START_TIME) / 1000000 ))
    echo "Wall time: ${ELAPSED_MS}ms"
else
    echo "SKIP: vcgencmd not available (not RPi 5)"
fi

echo ""
echo "=== Done ==="
