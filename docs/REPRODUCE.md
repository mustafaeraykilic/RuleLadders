# How to reproduce the study

Python 3.11 or later and R 4.5 or later. No key is stored here: the code reads `HF_TOKEN`, `EVREN_API_KEY`, and
`ANTHROPIC_API_KEY` from the environment. Enter a key at a hidden prompt (`read -rs HF_TOKEN && export HF_TOKEN`),
never in a file or on a command line. Accept each provider's terms yourself before the first run.

## 1. Install and test

```bash
pip install -e ".[dev,live]"
pytest -q
```

## 2. Cases and answer key

```bash
python -m ruleladder.generate_vignettes --out-dir data --passages data/passages_locked.json --require-verbatim
```

The generator is deterministic: the SHA-256 sums of its output must equal those in `data/MANIFEST.json`. The file
`passages_locked.json` is released with the cases; until then, its texts can be read in `data/rule_passages.csv`.

## 3. Core models (one rented 80 GB GPU, vLLM 0.35.0, 16-bit)

The four models ran one after another on the same GPU with the same server flags (`scripts/run_vllm.sh`). Their
revisions are in `osf/MAIN_RUN_CHECK.md` and in Table S4 of the paper. The main run took about 19 hours of GPU time.

```bash
bash scripts/vast_main.sh preflight    # access, GPU, disk, and the case file against the manifest
bash scripts/vast_main.sh smoke        # a short test on pilot cases
bash scripts/vast_main.sh run          # 36,312 calls per MedGemma 2 model and 26,292 per Gemma 4 model
python scripts/verify_vast.py --help   # checks that every planned reply is there; reads no outcome
```

Settings: temperature 1.0, top-p 0.95, top-k 64, three runs per case with different seeds, and at most 8,192 output
tokens, or 16,384 with thinking.

## 4. Larger open models (EVREN gateway)

```bash
python -m ruleladder.gateway check
python -m ruleladder.gateway smoke
python -m ruleladder.gateway run --confirm-registered --models gemma-4-31b
```

The other models are `qwen3.8-flash-next`, `deepseek-v4.1-flash`, and `glm-5.3`. The gateway does not let the caller fix
a model version, so the model cards it returned are kept with the replies.

## 5. Claude models (Anthropic Message Batches API)

```bash
python -m ruleladder.claude_eval check
python -m ruleladder.claude_eval smoke --max-usd 3
python -m ruleladder.claude_eval run --confirm-registered --model claude-haiku-5-5 --mode batch --subset all \
    --arms closed_book calc_tool rule_supplied rule_plus_thinking --replicates 3 --max-usd 10
```

Sonnet 5.5 answered every case three times, and Opus 5.5 and Fable 5.2 once, each with `--arms closed_book
rule_supplied`. These models do not accept sampling settings. They think at low effort in the standard arms and at high
effort in the thinking arms.

## 6. Score

```bash
python -m ruleladder.score_and_analyze --vignettes data/vignettes_full.jsonl --results "results/main_*.jsonl" \
    --out-dir scored/registered_core --role medical_26b=google/medgemma-2-26B-A4B-it \
    --role base_26b=google/gemma-4-26B-A4B-it --role medical_e4b=google/medgemma-2-E4B-it
```

Each group of replies is scored apart in the same way. The analysis in R and the figures start from the
`scored_records.csv` that this step writes; `paper/README.md` lists the groups.
