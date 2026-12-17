#!/usr/bin/env bash
# Pilot driver for one rented GPU instance (written for the Vast template "RuleLadder pilot - vLLM 0.35.0").
#
#   bash scripts/vast_pilot.sh preflight   # token, access to the three models, GPU, disk, vLLM; then downloads the weights
#   bash scripts/vast_pilot.sh smoke       # 380 calls on MedGemma 2 E4B; prints what worked and a time forecast
#   bash scripts/vast_pilot.sh run         # the pilot: three models, one after another; packs the results; stops the instance
#   bash scripts/vast_pilot.sh status      # how many replies each result file holds
#   bash scripts/vast_pilot.sh pack        # results -> /workspace/pilot_results.tar.gz
#
# AUTO_STOP=0 keeps the instance running after "run" (default 1: it is stopped, so the GPU is no longer billed;
# the disk is billed until the instance is destroyed).
# Never point this at data/vignettes_full.jsonl: the pilot uses data/vignettes_pilot.jsonl only.

set -uo pipefail
cd "$(dirname "$0")/.."

MODELS=(google/medgemma-2-E4B-it google/medgemma-2-26B-A4B-it google/gemma-4-26B-A4B-it)
NAMES=(pilot_medgemma2_e4b pilot_medgemma2_26b pilot_gemma4_26b)
PILOT=data/vignettes_pilot.jsonl
LOG=results/pilot_driver.log
mkdir -p results

say() { echo "[$(date -u +%H:%M:%S)] $*" | tee -a "$LOG"; }

preflight() {
  local bad=0
  if [ -z "${HF_TOKEN:-}" ]; then
    echo "FAIL  HF_TOKEN is not set in this shell. Add it in the Vast account settings (Environment Variables)"
    echo "      before renting, or type:  read -rs HF_TOKEN && export HF_TOKEN"
    return 1
  fi
  echo "ok    HF_TOKEN is set"
  python3 - "${MODELS[@]}" <<'PY' || bad=1
import sys
from huggingface_hub import hf_hub_download, model_info
bad = 0
for m in sys.argv[1:]:
    try:
        sha = model_info(m).sha
        hf_hub_download(m, "config.json", revision=sha)   # a gated repository refuses this without accepted terms
        print(f"ok    access to {m} at revision {sha}")
    except Exception as exc:
        bad = 1
        print(f"FAIL  {m}: {type(exc).__name__}: {str(exc)[:200]}")
sys.exit(bad)
PY
  local vram free
  vram=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -1)
  if [ "${vram:-0}" -ge 79000 ]; then echo "ok    GPU memory ${vram} MiB"; else echo "FAIL  GPU memory ${vram:-unknown} MiB (need 80 GB)"; bad=1; fi
  free=$(df -BG --output=avail "${HF_HOME:-$HOME}" 2>/dev/null | tail -1 | tr -dc 0-9)
  if [ "${free:-0}" -ge 150 ]; then echo "ok    free disk ${free} GB"; else echo "FAIL  free disk ${free:-unknown} GB (need 150)"; bad=1; fi
  if python3 -c "import vllm, openai; print('ok    vLLM', vllm.__version__, '| openai', openai.__version__)"; then :; else echo "FAIL  vLLM or the openai client is missing"; bad=1; fi
  python3 -c "import ruleladder; print('ok    ruleladder', ruleladder.__version__)" || { echo "FAIL  ruleladder is not installed"; bad=1; }
  [ -f "$PILOT" ] && echo "ok    $PILOT ($(wc -l < "$PILOT") cases)" || { echo "FAIL  $PILOT is missing"; bad=1; }
  [ "$bad" -eq 0 ] || { echo "Preflight failed: nothing was downloaded."; return 1; }
  for m in "${MODELS[@]}"; do
    say "downloading $m"
    hf download "$m" > /dev/null || { say "FAIL  download of $m"; return 1; }
  done
  say "weights are on disk: $(du -sh "${HF_HOME:-$HOME/.cache/huggingface}" 2>/dev/null | cut -f1)"
}

summary() {  # summary RESULT_FILE [WALL_SECONDS]
  python3 - "$1" "${2:-0}" <<'PY'
import json, sys, collections
path, wall = sys.argv[1], float(sys.argv[2])
recs = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
n = len(recs)
by = collections.defaultdict(list)
for r in recs:
    by[r["arm"]].append(r)
print(f"{n} replies in {path}")
print(f"{'arm':22s} {'n':>5s} {'api err':>8s} {'no JSON':>8s} {'cut off':>8s} {'tool use':>9s} {'thinking':>9s} {'out tok/reply':>14s}")
for arm, rs in by.items():
    out = sum(r["usage"]["completion_tokens"] for r in rs) / max(1, len(rs))
    print(f"{arm:22s} {len(rs):5d} {sum(bool(r.get('api_error')) for r in rs):8d} "
          f"{sum(r.get('parsed_json') is None for r in rs):8d} {sum(r.get('finish_reason') == 'length' for r in rs):8d} "
          f"{sum(bool(r.get('tool_trace')) for r in rs):9d} {sum(bool(r.get('thought_trace')) for r in rs):9d} {out:14.0f}")
tok = sum(r["usage"]["completion_tokens"] for r in recs)
if wall > 0 and n:
    print(f"wall time {wall/60:.1f} min for the replies; {tok/wall:.0f} output tokens per second in total")
    # the pilot is 5,224 calls per model, 831 of them with thinking
    think = [r for r in recs if r["decoding"]["enable_thinking"]]
    plain = [r for r in recs if not r["decoding"]["enable_thinking"]]
    if think and plain and tok:
        t_think = sum(r["usage"]["completion_tokens"] for r in think) / len(think)
        t_plain = sum(r["usage"]["completion_tokens"] for r in plain) / len(plain)
        est = (831 * t_think + 4393 * t_plain) / (tok / wall) / 3600
        print(f"forecast for the pilot on this model at this rate: {est:.1f} hours")
PY
}

smoke() {
  rm -f results/smoke_e4b.jsonl results/smoke_e4b.jsonl.meta.json
  local t0 t1
  t0=$(date +%s)
  SUBSET=near bash scripts/run_vllm.sh "${MODELS[0]}" smoke_e4b "$PILOT" 1 2>&1 | tee -a "$LOG"
  local rc=${PIPESTATUS[0]}
  t1=$(date +%s)
  if [ "$rc" -ne 0 ] || [ ! -s results/smoke_e4b.jsonl ]; then
    echo "Smoke test failed. Last lines of the server log:"; tail -n 30 results/smoke_e4b_vllm.log 2>/dev/null
    return 1
  fi
  # time of the replies only: from the first to the last reply, not the model load
  local wall
  wall=$(python3 -c "
import json,datetime as d
t=[d.datetime.fromisoformat(json.loads(l)['timestamp_utc']) for l in open('results/smoke_e4b.jsonl') if l.strip()]
print(max(1,(max(t)-min(t)).total_seconds()))")
  summary results/smoke_e4b.jsonl "$wall"
  echo "whole smoke step, model load included: $(( (t1 - t0) / 60 )) min"
  echo "Read before the pilot: api err and no JSON should be near 0; tool use > 0 in calc_tool; thinking > 0 only in rule_plus_thinking."
}

status() {
  for n in "${NAMES[@]}" smoke_e4b; do
    for f in results/${n}.jsonl results/${n}_order_first.jsonl results/${n}_order_only.jsonl results/${n}_condition_written.jsonl results/${n}_greedy.jsonl; do
      [ -f "$f" ] && printf "%7d  %s\n" "$(wc -l < "$f")" "$f"
    done
  done
  echo "expected per model: 3324 main, 570 for each of the three formats, 190 greedy (5,224 in all)"
}

pack() {
  tar -czf /workspace/pilot_results.tar.gz results 2>/dev/null || tar -czf pilot_results.tar.gz results
  ls -la /workspace/pilot_results.tar.gz 2>/dev/null || ls -la pilot_results.tar.gz
}

run() {
  local i t0
  for i in 0 1 2; do
    t0=$(date +%s)
    say "start ${MODELS[$i]}"
    SUBSTUDIES=formats bash scripts/run_vllm.sh "${MODELS[$i]}" "${NAMES[$i]}" "$PILOT" 3 >> "$LOG" 2>&1 \
      && say "done  ${MODELS[$i]} in $(( ($(date +%s) - t0) / 60 )) min" \
      || say "FAIL  ${MODELS[$i]} after $(( ($(date +%s) - t0) / 60 )) min (see results/${NAMES[$i]}_vllm.log); going on with the next model"
  done
  status | tee -a "$LOG"
  pack | tee -a "$LOG"
  say "pilot finished"
  if [ "${AUTO_STOP:-1}" = "1" ] && command -v vastai > /dev/null && [ -n "${CONTAINER_ID:-}" ]; then
    say "stopping the instance (GPU billing ends; destroy it after downloading the results)"
    vastai stop instance "$CONTAINER_ID" >> "$LOG" 2>&1 || say "could not stop the instance: stop it by hand"
  fi
}

case "${1:-}" in
  preflight|smoke|run|status|pack) "$1" ;;
  *) sed -n 2,13p "$0" ;;
esac
