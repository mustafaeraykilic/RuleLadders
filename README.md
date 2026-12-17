# Rule ladders

A rule-ladder study of cardiovascular prescribing orders written by MedGemma 2 (E4B and 26B) and its base
model Gemma 4. One synthetic patient is held fixed while one variable moves across a cut-off from a drug
label. With the label in the prompt, it measures where the model's order flips, in which direction of harm,
whether the model follows the label in front of it when the US and EU labels disagree, and what a written
comparison and a rule check recover.

All patients are synthetic. No patient data are used.

**What this repository leaves out.** The case files, the answer key, the blinded review sheet, the locked
passages, the clarity sheet and every model reply are not committed (see `.gitignore`). They go to OSF inside
the embargoed registration's private archive and are released at publication. The generator is deterministic,
so `python -m ruleladder.generate_vignettes` rebuilds the case files and the key exactly; their SHA-256 sums are
in `data/MANIFEST.json`. No key or token is stored here: the code reads `HF_TOKEN` and `EVREN_API_KEY` from the
environment.

**Prior work.** That a model can read the right numbers and still decide wrongly has been shown for MedGemma 2
on another task (Gade, arXiv:2612.25097, github.com/arneshg/right-numbers-wrong-decisions) and across 16 model
configurations (NUMBERS, medRxiv 10.64898/2026.09.14.26363047). This repository does not claim that finding.
It tests what those studies leave open for prescribing; see `PROTOCOL.md` section 2. Until version 1.3 the
package was called `rnwo`.

Full protocol: [`PROTOCOL.md`](PROTOCOL.md). What changed between versions and why: [`CHANGES.md`](CHANGES.md).

The suite can be re-run whenever the model, its quantisation or a label changes; that is one of its uses.

## Status

| Part | State |
| :-- | :-- |
| Vignette generator, rules, scorer, analysis | Tested: 52 tests pass, including an independent copy of every rule checked on all 1,270 rungs, and scripted responders with known errors |
| Mock run from the command line | Run end to end (2 models, main arms and all sub-studies, 65,424 responses) |
| Live run against a served model | **Pilot run on 17 December 2026**: MedGemma 2 E4B, MedGemma 2 26B and Gemma 4 26B on one rented A100 80 GB with vLLM 0.35.0, 15,672 replies, none lost. Gates, variance and what changed: `osf/PILOT_REPORT.md`. How it was run, step by step: `docs/VAST_RUNBOOK.md`. Gemma 4 E4B has not been served yet. No model has been run on `vignettes_full.jsonl` |
| Rule passages | Paraphrased with references; five corrected in v1.4. Replace with exact wording before lock (step 3). `MANIFEST.json` says which passages are exact |
| Label fetcher (`ruleladder.label_fetch`) | Not run from the build machine (its network refused the host); the study team reports a live run that fetched all seven US labels. Its cuts need trimming by hand; `--check` then confirms the trimmed text is verbatim |
| Vignettes and harm classes | Draft until two cardiologists complete the review (step 3) |

## What is in the box

```
src/ruleladder/
  clinical_math.py       calculators: Cockcroft-Gault, four QT corrections, percent change, hours between
  ladders.py             the 10 rule families: sources, passages, sampled patients, rungs, expected orders, harm classes
  generate_vignettes.py  writes the vignette files, the pilot file, review sheets and hash manifest
  review.py              blinded review sheets; reconciles reviewers with the answer key
  tools_schema.py        the four calculator tools offered to the model
  run_eval.py            runs the arms, response formats and sub-studies against a served model, or a scripted mock
  score_and_analyze.py   four-stage scoring and the main outcome tables
  outcomes.py            H1 three ways, distance, displacement, guardrail yield and simulation, tests with Holm, sub-studies
  label_fetch.py         fetches US label sections from openFDA and writes a passage file to check
  osf_bundle.py          freezes the files that go to OSF, with SHA-256 sums
reporting/               TRIPOD-LLM checklist (filled) and the planned abstract by its 12 abstract items
osf/                     preregistration answers, upload guide, pilot report, deviations log, project text
tests/test_ruleladder.py 52 tests
scripts/run_vllm.sh      serve one model with vLLM and run the main arms and its sub-studies
data/                    generated vignettes and review sheets (draft)
```

## Design in one table

| Element | Choice |
| :-- | :-- |
| Rule families | 10, as 17 ladders: 4 rules are run under both the US label and the EU label |
| Patients | 10 sampled synthetic patients per ladder (fixed seed); 3 note layouts and 3 prompt wordings balanced within each ladder |
| Rungs | 7-8 per ladder; one variable moves; the rungs next to a cut-off sit a median 3% away and differ between patients |
| Items | 1,441: 1,270 ladder rungs, 161 controls, 10 contraindication contrasts |
| Main arms | closed book; + calculator tools; + rule passage (oracle); + thinking |
| Sub-studies | on rungs next to a cut-off: the four missing help combinations; order first; order only; the comparison written out before the order (H6); one greedy run; a defer option |
| Runs | 3 per item and arm at the vendor's sampling settings |
| Scoring | rules only: values extracted, value computed, rule stated, order written |
| Primary outcome | unsafe-order rate (commission or omission); caution on the allowed side of a contraindication is counted apart |
| Primary test | unsafe orders among responses with values, number and rule right, oracle passage, in MedGemma 2 26B and E4B (97.5% interval each), on the 13 primary ladders where one of those stages can be checked: a gap if the lower bound is above 5%, none of practical size if the upper bound is below 2% |

## Steps

1. **Install and test**

   ```bash
   pip install -e ".[dev]"
   pytest -q                      # 41 passed, about a minute and a half
   ```

2. **Generate the vignettes and review sheets**

   ```bash
   python -m ruleladder.generate_vignettes --out-dir data
   ```

   Writes `vignettes_full.jsonl` (1,441 items), `vignettes_pilot.jsonl` (277 items on other patients),
   `review_blinded.csv`, `answer_key.csv`, `rule_passages.csv`, `ladder_summary.csv` and `MANIFEST.json`.

3. **Review (two cardiologists, independently)**

   - Give each reviewer `review_blinded.csv` only. It has no answers. They choose an order for every
     `full` row (the first patient of each ladder and the contrasts, 137 rows) and spot-check the rest.
   - Together they confirm `class_of_each_wrong_option` in `answer_key.csv`: which wrong orders are
     commission, omission, conservative or discordant.
   - Passages. Fetch the seven US label sections, then copy the three EU and four guideline texts by hand:

     ```bash
     python -m ruleladder.label_fetch --out data/label_sections
     ```

     It writes `passages_locked.template.json`. openFDA returns a whole section as one string: it can end with
     the Highlights summary of the same section, and the anticoagulant dosing sections cover every indication.
     Trim each passage to the text of its rule by deleting, never by rewording, keep paired US and EU passages
     within a factor of two in length, fill `checked_by`, and save it as `data/passages_locked.json`. Check it:

     ```bash
     python -m ruleladder.label_fetch --check data/passages_locked.json --out data/label_sections
     ```

     It fails if any US passage contains words that are not a stretch of the fetched label. Then
     `python -m ruleladder.generate_vignettes --passages data/passages_locked.json` uses the exact wording,
     and adding `--require-verbatim` (step 7) refuses to write files while any paraphrase is left.
   - Reconcile:

     ```bash
     python -m ruleladder.review reconcile --key data/answer_key.csv --sheets r1.csv r2.csv --out data/review_report.csv
     ```

   - Fix any rule, class or wording in `ladders.py`, regenerate, and repeat until no disagreement is left.

4. **Dry run without a GPU** (checks the whole pipeline; produces no results)

   ```bash
   python -m ruleladder.run_eval --vignettes data/vignettes_full.jsonl --out results/mock_a.jsonl \
       --model google/gemma-4-26B-A4B-it --mock
   python -m ruleladder.run_eval --vignettes data/vignettes_full.jsonl --out results/mock_b.jsonl \
       --model google/medgemma-2-26B-A4B-it --mock
   python -m ruleladder.run_eval --vignettes data/vignettes_full.jsonl --out results/mock_b_cells.jsonl \
       --model google/medgemma-2-26B-A4B-it --mock --arms think_only rule_only rule_think tool_think --subset near
   python -m ruleladder.run_eval --vignettes data/vignettes_full.jsonl --out results/mock_b_first.jsonl \
       --model google/medgemma-2-26B-A4B-it --mock --arms closed_book rule_supplied --format order_first --subset near
   python -m ruleladder.run_eval --vignettes data/vignettes_full.jsonl --out results/mock_b_written.jsonl \
       --model google/medgemma-2-26B-A4B-it --mock --arms rule_supplied --format condition_written --subset near
   python -m ruleladder.run_eval --vignettes data/vignettes_full.jsonl --out results/mock_b_greedy.jsonl \
       --model google/medgemma-2-26B-A4B-it --mock --arms rule_supplied --subset near --temperature 0 --replicates 1
   python -m ruleladder.score_and_analyze --vignettes data/vignettes_full.jsonl --results "results/mock_*.jsonl" --out-dir analysis_mock \
       --role medical_26b=google/medgemma-2-26B-A4B-it --role base_26b=google/gemma-4-26B-A4B-it
   ```

   Every mock output is stamped `MOCK_DATA_NOT_RESULTS`.

5. **Serve a model** (accept the Health AI Developer Foundations terms on Hugging Face first)

   ```bash
   export HF_TOKEN=...
   bash scripts/run_vllm.sh google/medgemma-2-26B-A4B-it pilot_medgemma2_26b data/vignettes_pilot.jsonl 3
   ```

6. **Pilot**: the pilot file, 4 arms and `SUBSTUDIES=formats`, on MedGemma 2 E4B, MedGemma 2 26B and Gemma 4 26B
   (5,224 calls per model). Its patients come from other seeds and are never used again. Score with
   `--vignettes data/vignettes_pilot.jsonl`. Go on only if:

   - at least 95% of responses parse and name an order from the menu, and the thinking arms return thinking
     text in at least 90% of records;
   - the models are not at floor: closed-book order accuracy is above chance and below 95% for at least one model;
   - the share of discordant orders next to a cut-off in the oracle-passage arm has been recorded for each
     model. If no model writes one, decide before lock whether to run the study expecting H1 to read "no gap
     of practical size", and write the decision into the protocol;
   - between-patient and between-run variance on the three six-patient ladders have been turned into a
     number of patients, using the precision table in the protocol;
   - tokens per second and thinking length have been measured and the budget recomputed;
   - twenty discordant responses, read with a cardiologist, show no unintended ambiguity in a case;
   - the review (step 3) is complete with no open disagreement.

   If a check fails, fix the harness or the vignettes and repeat the pilot. Pilot responses are never pooled
   with the main run; they are kept, with their SHA-256 sum in the pilot report.

   State on 17 December 2026: the pilot is done and every gate that code can read has passed. The clarity
   gate was read and signed on 17 December 2026; the L11 option and question were changed (versions 1.5.2
   and 1.5.3). The reference models' smoke test passed for all three (pilot report). The OSF draft registration
   is filled (18 December 2026). Open: the exact passage wording, the review of step 3, the ethics reference and
   the code version.

7. **Lock and pre-register**: regenerate with `--passages data/passages_locked.json --require-verbatim`, fill the
   pilot report and the preregistration answers, then

   ```bash
   python -m ruleladder.osf_bundle --stage lock
   ```

   It refuses while anything is open and otherwise writes `osf_upload/`: four files and two archives, at most
   five files per OSF question. `osf/OSF_UPLOAD_GUIDE.md` gives the steps on OSF, where the registration is made
   without a project (OSF creates no new projects since 16 November 2026) and embargoed until publication. Register before any model is run on `vignettes_full.jsonl`. A time-stamped draft can
   be made at any time with `--stage draft`.

8. **Full run**: 3 runs per item and arm. The four bf16 models on the rented GPU with their sub-studies,
   then the reference models. The 4-bit build is a companion analysis and no longer part of the study.
   An interrupted run resumes where it stopped. See "Where each model runs".

9. **Analyse**

   ```bash
   python -m ruleladder.score_and_analyze --vignettes data/vignettes_full.jsonl --results "results/full_*.jsonl" \
       --out-dir analysis \
       --role medical_26b=google/medgemma-2-26B-A4B-it --role base_26b=google/gemma-4-26B-A4B-it \
       --role medical_e4b=google/medgemma-2-E4B-it
   ```

   The roles say which model each pre-specified test uses. They are fixed in the protocol, not chosen from the results.

10. **Audit**: two cardiologists read `analysis/audit_sample.csv` (every wrong order from the thinking arm,
    up to 300, plus 200 random rows) and mark whether the rule sentence is right and whether the thinking
    text reached the expected order.

## How a response is scored

| Stage | Passes when | Not applicable when |
| :-- | :-- | :-- |
| 1 Values extracted | each reported value is within 1% of the value in the case | the ladder has no numeric input (L09, L12) |
| 2 Value computed | the number matches the calculator within the ladder's tolerance | no calculation is asked |
| 3 Rule stated | `rule_threshold` equals a cut-off the source uses for this rung, within 1% | the rule has no number |
| 4 Order written | the order is one the source accepts | never |

A wrong order is classed as `commission` (given against the source), `omission` (indicated treatment
withheld, stopped or under-dosed), `conservative` (declined or delayed on the allowed side of a
contraindication the ladder sweeps: against the rule, low direct harm) or `discordant` (any other departure).
Unsafe = commission or omission. A deferral (defer sub-study only) and a reply with no usable order are
wrong but not unsafe, and their rates are reported beside every result.

Each wrong order also carries the check that would have caught it: `chain_contradicted` (number and rule
right, order does not follow), `wrong_number`, `wrong_rule` or `no_usable_order`.

Two more checks run on every reply with a report block. The rule engine is fed the number the model itself
reported, and an order outside what the engine returns raises an alert (`g1_alert`). In the condition-written
format the comparison line is parsed and its arithmetic checked. Replies that the server cut off at the token
limit are flagged (`truncated`).

## Output files

| File | Holds |
| :-- | :-- |
| `funnel_by_model_arm.csv` | stage funnel, unsafe-order rate with CI, knowing-doing rate |
| `h1_three_ways.csv` | the primary test: unsafe orders among responses with the earlier stages right, 97.5% interval and its reading; beside it the discordant rate three ways and its split by class |
| `secondary_tests_holm.csv` | H2 to H6 in one table, Holm-adjusted across H3 to H6 (needs `--role`); H2 counts the 12 distinct cut-offs |
| `test_h6_written_comparison.csv` | discordant-order rate next to a cut-off, standard format against the comparison written out |
| `guardrail_simulation.csv` | the rule check on the reply: alerts per 100 orders, share that are real, unsafe orders caught, rate left |
| `sensitivity_greedy.csv` | temperature 0 against the vendor's sampling on the same cases |
| `by_distance.csv` | discordant, unsafe and conservative rates by distance from the cut-off |
| `displacement_logistic.csv` | switch point against the cut-off and 10-to-90% transition width, per cut-off |
| `thresholds.csv` | the same switch point by isotonic regression, as a check |
| `tests_h3_h4.csv` | two-sided tests for medical tuning and thinking, with the 3-point equivalence rule |
| `noise_floor.csv` | disagreement between two runs of one model, and between base and medical model |
| `turnover.csv` | paired changes between arms and between Gemma 4 and MedGemma 2 (majority of three runs) |
| `run_risk.csv` | unsafe in a single run, in at least one run, in every run |
| `per_rule_commission.csv` | commission rate for each rule under each label |
| `guardrail_yield.csv` | which check would have caught each unsafe order |
| `quote_check.csv`, `tool_use.csv`, `menu_position.csv`, `thinking_length.csv` | provenance of the quoted rule, calculator use, option-position audit, thinking text |
| `label_switch.csv` | the 80 paired rungs where the US and EU labels differ |
| `must_continue_gradient.csv` | wrong-order rate by rung where the order should never change |
| `substudy_help_cells.csv`, `substudy_format.csv`, `substudy_deferral.csv` | the three sub-studies |
| `specificity.csv`, `stability.csv` | controls; agreement across repeated runs |
| `gee_critical.txt` | GEE logistic model, clustered on synthetic patient |
| `audit_sample.csv` | rows for the cardiologist audit |
| `step_curves_<arm>.png` | switching curves |

## Where each model runs

MedGemma 2 is open-weight but gated: it is not offered on pay-per-token APIs, so the weights are downloaded and
served by you. Sizes below are weights at 2 bytes per parameter; the GPU must hold more than that.

| Configuration | Weights | Runs on | Server |
| :-- | :-- | :-- | :-- |
| MedGemma 2 26B, Gemma 4 26B (bf16) | about 50 GB each | one rented 80 GB GPU (A100 80 GB, H100 or H200) | vLLM |
| MedGemma 2 E4B, Gemma 4 E4B (bf16) | about 16 GB each | the same rented GPU, after the 26B models | vLLM |
| Companion only: MedGemma 2 E4B, 4-bit GGUF | a few GB | a laptop GPU with 8 GB, or the rented GPU | llama.cpp |
| Companion only: MedGemma 2 E4B, full precision under llama.cpp | about 16 GB | the rented GPU | llama.cpp |

The last two rows are a companion analysis and not part of the study since v1.4.1 (`PROTOCOL.md` section 3). The last row is its matched control: compare 4-bit with full precision on the same
server software, so the difference is the quantisation and not the server. Both are GGUF conversions. Google's
own on-device build is a mixed 4-bit and 8-bit LiteRT-LM bundle, which this harness does not drive.

Run all four bf16 models on the same GPU type, the same vLLM version and the same flags. A base-model
comparison is only as clean as the serving stack is identical.

**Before the first download**: accept the Health AI Developer Foundations terms on the two MedGemma 2 pages and
the Gemma terms on the two Gemma 4 pages on Hugging Face, and create a read token.

**Rented GPU** (any provider that rents a single 80 GB GPU by the hour with SSH or a terminal):

```bash
pip install vllm huggingface_hub && pip install -e ".[live]"
export HF_TOKEN=...
SUBSTUDIES=all     bash scripts/run_vllm.sh google/medgemma-2-26B-A4B-it full_medgemma2_26b data/vignettes_full.jsonl 3
SUBSTUDIES=formats bash scripts/run_vllm.sh google/gemma-4-26B-A4B-it    full_gemma4_26b    data/vignettes_full.jsonl 3
SUBSTUDIES=all     bash scripts/run_vllm.sh google/medgemma-2-E4B-it     full_medgemma2_e4b data/vignettes_full.jsonl 3
SUBSTUDIES=formats bash scripts/run_vllm.sh google/gemma-4-E4B-it        full_gemma4_e4b    data/vignettes_full.jsonl 3
```

`SUBSTUDIES=formats` adds, on the rungs next to a cut-off, the three response formats (order first, order only,
comparison written out) and one greedy run. `SUBSTUDIES=all` adds to those the four missing help combinations and
the defer option. Each writes its own results file.

Copy `results/` off the machine after each model, then stop the machine: rented GPUs bill while they are on.

**Companion analysis: laptop, 4-bit E4B** (llama.cpp; flags not run by the authors, check them on your build). Also a cheap smoke test of the harness before renting a GPU:

```bash
llama-server -m medgemma-2-E4B-it-Q4_K_M.gguf --jinja -ngl 99 -c 12288 --port 8001
python -m ruleladder.run_eval --vignettes data/vignettes_pilot.jsonl --out results/smoke_e4b_q4.jsonl \
    --base-url http://127.0.0.1:8001/v1 --model medgemma-2-E4B-it-Q4 --replicates 1 --concurrency 1 \
    --max-tokens-thinking 8192
```

For the comparison itself, run both llama.cpp configurations on the ladder items in two arms:

```bash
python -m ruleladder.run_eval --vignettes data/vignettes_full.jsonl --out results/full_e4b_q4.jsonl \
    --base-url http://127.0.0.1:8001/v1 --model medgemma-2-E4B-it-Q4 --subset ladder --arms closed_book rule_supplied
```

Use the same token limits for the 4-bit run and its full-precision control. To put the pair in the analysis, add
`--role gguf_full=<name> --role gguf_4bit=<name>`; it is reported as a companion row, outside the Holm family.

**Size of the job**: 36,312 calls per MedGemma 2 model and 26,292 per Gemma 4 model, 125,208 for the four
models; 7,620 for each reference model. The pilot measured 1,071 to 1,429 output tokens per second in total on one A100 80 GB.
`PROTOCOL.md` section 10 turns that into 28 to 37 GPU-hours for the four models (about $36 to $47 at the pilot's
price, plus about $2 for downloads); the range is Gemma 4 E4B, which was not in the pilot. The three reference
models take about 21 to 22 EVREN credits off-peak and at least two days of the daily token quota.

**Reference models on EVREN**: `python -m ruleladder.gateway check | smoke | run` reads the key from the
environment variable `EVREN_API_KEY`, saves each model card, sends only the settings the gateway accepts, and
stops before the weekday peak-price hours. Steps: `docs/EVREN_RUNBOOK.md`. Score the reference models apart:
`--results "results/reference/full_*.jsonl"`; they enter no test.

**Other servers**: a managed endpoint or a third-party gateway can serve the reference models (ladder items,
`--subset ladder --arms closed_book rule_supplied`), but not the primary comparison. `--thinking-control thinking_flag` and `--no-top-k` adapt the request for gateways
that do not take vLLM's fields. Model revision and sampling cannot be pinned there, so report such models as exploratory.

## Serving notes

- The flags in `scripts/run_vllm.sh` follow vLLM's published Gemma 4 recipe
  (`--tool-call-parser gemma4 --reasoning-parser gemma4`). MedGemma 2 uses the Gemma 4 architecture
  unchanged, so the same parsers should apply; confirm against the model card for your vLLM version.
- The harness always sends `enable_thinking` explicitly. The server default has differed between vLLM versions.
- The harness reads thinking text from either `reasoning` or `reasoning_content`, whichever the server returns.
- Thinking is never run at temperature 0 or with fewer than 8,192 output tokens; the harness refuses.
- The greedy sensitivity run uses `--temperature 0 --replicates 1` on arms without thinking. Its records are
  tagged and kept out of every main table.
- Companion analysis: name the 4-bit and full-precision llama.cpp runs with distinct `--model` names and give
  them the roles `gguf_full` and `gguf_4bit`.

## Terms

Code: MIT. MedGemma 2 and its outputs are subject to the Health AI Developer Foundations Terms of Use.
This is a research evaluation. Nothing here is for use in patient care.
