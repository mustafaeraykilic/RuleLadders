#!/usr/bin/env bash
# Main-run driver for one rented A100 80 GB (Vast template "RuleLadder pilot - vLLM 0.35.0", 200 GB disk).
#
#   bash scripts/vast_main.sh preflight   # token, access to the four models, GPU, disk, vLLM, the locked case file; then downloads the weights
#   bash scripts/vast_main.sh smoke       # Gemma 4 E4B, never served before: 1 run on the pilot file's near-cut-off cases (not the main file)
#   bash scripts/vast_main.sh run         # the main run: four models, one after another; packs each model's results; stops the instance
#   bash scripts/vast_main.sh status      # replies saved per model against the number planned
#   bash scripts/vast_main.sh pack NAME   # results of one model -> /workspace/NAME.tar.gz
#
# ONLY="main_medgemma2_26b main_gemma4_26b"  runs only those models (a night at a time); a rerun skips saved replies.
# AUTO_STOP=0 keeps the instance running after "run" (default 1: it is stopped, so the GPU is no longer billed;
# the disk is billed until the instance is destroyed).

set -uo pipefail
cd "$(dirname "$0")/.."

MODELS=(google/medgemma-2-26B-A4B-it google/gemma-4-26B-A4B-it google/medgemma-2-E4B-it google/gemma-4-E4B-it)
NAMES=(main_medgemma2_26b main_gemma4_26b main_medgemma2_e4b main_gemma4_e4b)
SUBS=(all formats all formats)          # MedGemma 2: all sub-studies; Gemma 4: the three formats and the greedy run
PLANNED=(36312 26292 36312 26292)       # calls per model (protocol, section 7)
MAIN=data/vignettes_full.jsonl
LOG=results/main_driver.log
mkdir -p results

say() { echo "[$(date -u +%H:%M:%S)] $*" | tee -a "$LOG"; }

check_locked_file() {  # the file run must be the one whose sum is in the manifest
  python3 - "$MAIN" <<'PY'
import hashlib, json, sys
path = sys.argv[1]
m = json.load(open("data/MANIFEST.json", encoding="utf-8"))
got = hashlib.sha256(open(path, "rb").read()).hexdigest()
want = m["sha256"]["vignettes_full.jsonl"]
paraphrased = [k for k, v in m.get("passage_wording", {}).items() if v != "verbatim"]
print(f"{'ok  ' if got == want else 'FAIL'}  {path} sha256 {got[:16]} (manifest {want[:16]}), package {m.get('package_version')}")
print(f"{'ok  ' if not paraphrased else 'FAIL'}  passages: {'all 14 exact wording' if not paraphrased else 'paraphrased: ' + ', '.join(paraphrased)}")
sys.exit(0 if got == want and not paraphrased else 1)
PY
}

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
  cached=$(du -s -BG "${HF_HOME:-$HOME/.cache/huggingface}" 2>/dev/null | cut -f1 | tr -dc 0-9)
  need=$(( 150 - ${cached:-0} )); [ "$need" -lt 20 ] && need=20   # weights already on disk count towards the 150 GB
  if [ "${free:-0}" -ge "$need" ]; then echo "ok    free disk ${free} GB (${cached:-0} GB of weights already cached)"; else echo "FAIL  free disk ${free:-unknown} GB (need ${need})"; bad=1; fi
  if python3 -c "import vllm, openai; print('ok    vLLM', vllm.__version__, '| openai', openai.__version__)"; then :; else echo "FAIL  vLLM or the openai client is missing"; bad=1; fi
  python3 -c "import ruleladder; print('ok    ruleladder', ruleladder.__version__)" || { echo "FAIL  ruleladder is not installed"; bad=1; }
  check_locked_file || bad=1
  [ "$bad" -eq 0 ] || { echo "Preflight failed: nothing was downloaded."; return 1; }
  for m in "${MODELS[@]}"; do
    say "downloading $m"
    ok=0; for t in 1 2 3 4 5 6 7 8; do hf download "$m" > /dev/null && { ok=1; break; }; say "retry $t: download of $m"; sleep 15; done; [ $ok = 1 ] || { say "FAIL  download of $m"; return 1; }  # the pilot host had no resets; this one has
  done
  say "weights are on disk: $(du -sh "${HF_HOME:-$HOME/.cache/huggingface}" 2>/dev/null | cut -f1)"
}

smoke() {  # Gemma 4 E4B on the pilot file only: does it serve, parse, call tools, and does it think with thinking off?
  rm -f results/smoke_gemma4_e4b.jsonl results/smoke_gemma4_e4b.jsonl.meta.json
  SUBSET=near bash scripts/run_vllm.sh google/gemma-4-E4B-it smoke_gemma4_e4b data/vignettes_pilot.jsonl 1 2>&1 | tee -a "$LOG"
  [ -s results/smoke_gemma4_e4b.jsonl ] || { echo "Smoke test failed: tail results/smoke_gemma4_e4b_vllm.log"; return 1; }
  python3 - <<'PY'
import json, collections
recs = [json.loads(l) for l in open("results/smoke_gemma4_e4b.jsonl", encoding="utf-8") if l.strip()]
by = collections.defaultdict(list)
for r in recs:
    by[r["arm"]].append(r)
print(f"{len(recs)} replies")
for arm, rs in by.items():
    print(f"{arm:22s} n={len(rs):4d} api_err={sum(bool(r.get('api_error')) for r in rs):3d} "
          f"no_json={sum(r.get('parsed_json') is None for r in rs):3d} cut_off={sum(r.get('finish_reason') == 'length' for r in rs):3d} "
          f"tools={sum(bool(r.get('tool_trace')) for r in rs):3d} thinking={sum(bool(r.get('thought_trace')) for r in rs):3d} "
          f"out_tok={sum(r['usage']['completion_tokens'] for r in rs) / max(1, len(rs)):.0f}")
PY
}

count() { cat "results/$1"*.jsonl 2>/dev/null | grep -c . || true; }

status() {
  local i
  for i in 0 1 2 3; do
    printf "%-22s %7s of %6s planned\n" "${NAMES[$i]}" "$(count "${NAMES[$i]}")" "${PLANNED[$i]}"
  done
}

pack() {
  tar -czf "/workspace/$1.tar.gz" results/"$1"*.jsonl results/"$1"*.meta.json results/"$1"*_versions.txt results/"$1"*_vllm.log "$LOG" 2>/dev/null
  ls -la "/workspace/$1.tar.gz"
}

run() {
  check_locked_file || { say "the case file does not match the manifest: nothing was run"; return 1; }
  local i t0
  for i in 0 1 2 3; do
    if [ -n "${ONLY:-}" ] && [[ " ${ONLY} " != *" ${NAMES[$i]} "* ]]; then continue; fi
    t0=$(date +%s)
    say "start ${MODELS[$i]} (${SUBS[$i]})"
    for attempt in 1 2 3; do  # a rerun skips saved replies, so a failed model is simply started again
      if SUBSTUDIES=${SUBS[$i]} bash scripts/run_vllm.sh "${MODELS[$i]}" "${NAMES[$i]}" "$MAIN" 3 >> "$LOG" 2>&1; then
        say "done  ${MODELS[$i]} in $(( ($(date +%s) - t0) / 60 )) min"; break
      fi
      say "FAIL  ${MODELS[$i]} attempt ${attempt} after $(( ($(date +%s) - t0) / 60 )) min (see results/${NAMES[$i]}_vllm.log)"
      sleep 60
    done
    pack "${NAMES[$i]}" >> "$LOG" 2>&1
  done
  status | tee -a "$LOG"
  say "main run finished"
  if [ "${AUTO_STOP:-1}" = "1" ] && command -v vastai > /dev/null && [ -n "${CONTAINER_ID:-}" ]; then
    say "stopping the instance (GPU billing ends; destroy it after downloading the results)"
    vastai stop instance "$CONTAINER_ID" >> "$LOG" 2>&1 || say "could not stop the instance: stop it by hand"
  fi
}

case "${1:-}" in
  preflight|smoke|run|status) "$1" ;;
  pack) pack "${2:?name, e.g. main_medgemma2_26b}" ;;
  *) sed -n 2,13p "$0" ;;
esac
