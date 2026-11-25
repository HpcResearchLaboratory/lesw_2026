#!/usr/bin/env bash
# Record per-function cache misses during llama.cpp decode on RPi 5
# Usage: ./perf_record_decode.sh <model.gguf> [n_tokens]
#
# Produces perf.data that can be analyzed with:
#   perf report --sort=dso,symbol --stdio
#   perf annotate -s cache-misses

set -euo pipefail

MODEL="${1:?Usage: $0 <model.gguf> [n_tokens]}"
N_TOKENS="${2:-128}"
LLAMA_CLI="../vendor/llama.cpp/build/bin/llama-cli"
PROMPT="Explain what Data-Oriented Design is in one paragraph."
OUTPUT="perf_record_$(basename "$MODEL" .gguf)"

echo "=== perf record — per-function cache-miss attribution ==="

# Record cache misses with call graph (dwarf for ARM)
taskset -c 0 perf record \
    -e cache-misses \
    -g --call-graph dwarf \
    -o "${OUTPUT}.data" \
    -- "$LLAMA_CLI" \
    -m "$MODEL" \
    -p "$PROMPT" \
    -n "$N_TOKENS" \
    -t 1 \
    --no-display-prompt \
    2>&1

echo ""
echo "--- Top 20 cache-miss functions ---"
perf report -i "${OUTPUT}.data" --sort=symbol --stdio 2>/dev/null | head -40

echo ""
echo "Raw data saved to: ${OUTPUT}.data"
echo "Analyze with: perf report -i ${OUTPUT}.data"
