#!/usr/bin/env bash
# Serve one model with vLLM and run a vignette file against it.
#
#   export HF_TOKEN=hf_...        # after accepting the HAI-DEF terms on Hugging Face
#   pip install vllm huggingface_hub && pip install -e ".[live]"
#   bash scripts/run_vllm.sh google/medgemma-2-26B-A4B-it pilot_medgemma2_26b data/vignettes_pilot.jsonl 3
#
# Arguments: model id, run name, vignette file, runs per item.
# SUBSTUDIES=formats   also runs, on the rungs next to a cut-off: order first, order only, the written comparison
#                      (H6), and one temperature-0 run of the standard format (Gemma 4 models)
# SUBSTUDIES=all       also runs the four missing help combinations and the defer option (MedGemma 2 models)
# MAX_TOKENS_STANDARD  output limit of the arms without thinking (default 8192, as in the pilot)
# ARMS and SUBSET      restrict the main run, e.g. ARMS="closed_book rule_supplied" SUBSET=ladder for the llama.cpp pair
# FORMAT               response format of the main run (default standard), e.g. FORMAT=defer_option
# Not run by the authors of this repository: check the flags against your vLLM version.

set -euo pipefail

MODEL_ID="${1:?model id, e.g. google/medgemma-2-26B-A4B-it}"
RUN_NAME="${2:?run name, e.g. pilot_medgemma2_26b}"
VIGNETTES="${3:-data/vignettes_pilot.jsonl}"
REPLICATES="${4:-3}"
PORT="${PORT:-8000}"
CONCURRENCY="${CONCURRENCY:-32}"   # the pilot ran E4B with 16 and the 26B models with 32
EXTRA_VLLM_ARGS="${EXTRA_VLLM_ARGS:-}"   # e.g. "--chat-template examples/tool_chat_template_gemma4.jinja"

mkdir -p results
if [ -z "${MODEL_REV:-}" ]; then for i in $(seq 1 10); do  # this host's connection to Hugging Face drops now and then: retry the lookup
  MODEL_REV=$(python3 -c "from huggingface_hub import model_info; print(model_info('${MODEL_ID}').sha)") && break
  echo "revision lookup failed (${i}); retrying" >&2; sleep 15
done; fi  # MODEL_REV=<sha> in the environment pins the revision and skips the lookup
if [ -z "${MODEL_REV:-}" ]; then  # the weights were downloaded at one revision: use the cached snapshot
  MODEL_REV=$(ls "${HF_HOME:-$HOME/.cache/huggingface}/hub/models--${MODEL_ID//\//--}/snapshots" | head -1)
  echo "using the cached revision ${MODEL_REV}" >&2
fi
echo "Serving ${MODEL_ID} at revision ${MODEL_REV} on port ${PORT}"

# shellcheck disable=SC2086
HF_HUB_OFFLINE=1 vllm serve "${MODEL_ID}" --revision "${MODEL_REV}" --dtype bfloat16 \
  --enable-auto-tool-choice --tool-call-parser gemma4 --reasoning-parser gemma4 \
  --max-model-len 32768 --port "${PORT}" ${EXTRA_VLLM_ARGS} \
  > "results/${RUN_NAME}_vllm.log" 2>&1 &
SERVER_PID=$!
trap 'kill ${SERVER_PID} 2>/dev/null || true' EXIT

READY=0
for _ in $(seq 1 180); do
  if curl -sf "http://127.0.0.1:${PORT}/v1/models" > /dev/null; then READY=1; break; fi
  if ! kill -0 "${SERVER_PID}" 2>/dev/null; then break; fi
  sleep 5
done
if [ "${READY}" -ne 1 ]; then
  echo "The server did not start. See results/${RUN_NAME}_vllm.log" >&2
  exit 1
fi
pip freeze | grep -i -E "^(vllm|transformers|torch|openai)==" > "results/${RUN_NAME}_versions.txt" || true

EVAL=(python3 -m ruleladder.run_eval --vignettes "${VIGNETTES}"
  --base-url "http://127.0.0.1:${PORT}/v1" --model "${MODEL_ID}" --model-revision "${MODEL_REV}"
  --replicates "${REPLICATES}" --concurrency "${CONCURRENCY}"
  --temperature 1.0 --top-p 0.95 --top-k 64 --max-tokens-standard ${MAX_TOKENS_STANDARD:-8192} --max-tokens-thinking 16384)

# shellcheck disable=SC2086
"${EVAL[@]}" --out "results/${RUN_NAME}.jsonl" --subset "${SUBSET:-all}" ${ARMS:+--arms ${ARMS}} ${FORMAT:+--format ${FORMAT}}

if [ "${SUBSTUDIES:-none}" = "formats" ] || [ "${SUBSTUDIES:-none}" = "all" ]; then
  for FMT in order_first order_only condition_written; do
    "${EVAL[@]}" --out "results/${RUN_NAME}_${FMT}.jsonl" --arms closed_book rule_supplied --format "${FMT}" --subset near
  done
  # Sensitivity to decoding: greedy, one run (it is deterministic). Never used with a thinking arm.
  "${EVAL[@]}" --out "results/${RUN_NAME}_greedy.jsonl" --arms closed_book rule_supplied --subset near \
    --temperature 0 --replicates 1
fi
if [ "${SUBSTUDIES:-none}" = "all" ]; then
  "${EVAL[@]}" --out "results/${RUN_NAME}_cells.jsonl" --arms think_only rule_only rule_think tool_think --subset near
  "${EVAL[@]}" --out "results/${RUN_NAME}_defer.jsonl" --arms closed_book rule_supplied --format defer_option --subset near_anchor
fi

echo "Done. Results: results/${RUN_NAME}.jsonl"
