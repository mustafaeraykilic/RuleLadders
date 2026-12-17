# Running on a rented Vast.ai GPU: what was done in the pilot, and the short path for the main run

Log of the pilot session of 17 December 2026 (instance 66419836: one A100 SXM4 80 GB, Poland, $1.270 per hour with a 200 GB disk, image `vastai/vllm:v0.35.0-cuda-13.2`). Times are Istanbul time.

## One-time set-up (done; not needed again)

1. Vast account: credit added by the account owner. No card on file and no automatic top-up, so the instance is stopped when the credit reaches zero.
2. Hugging Face: terms accepted for `google/medgemma-2-26B-A4B-it` and `google/medgemma-2-E4B-it` (both pages show "You have been granted access"). `google/gemma-4-26B-A4B-it` needs no approval.
3. Hugging Face read token created by the account owner and saved in Vast under Account settings, Environment Variables, as `HF_TOKEN`. Every new instance receives it. It is never put in a template, a file of this repository or a chat.
4. Private Vast template "RuleLadder pilot - vLLM 0.35.0 - 1x 80GB": Vast's vLLM image with the model auto-start removed, ports 1111 and 8080 only, `HF_HOME=/workspace/hf`, 200 GB disk, filter for one verified A100 80 GB.

## Steps of a run, in order, with what slowed the pilot down

| Step | What to do | Time in the pilot | Lesson |
| :-- | :-- | :-- | :-- |
| 1. Rent | Search page with the template selected; check the chips "Disk Size Min: 200 GB" and "Reliability Min: 99%"; Rent | 1 min | Scrolling over the filter panel moves its sliders; the disk size cannot be changed after renting |
| 2. Boot | Wait for status "running" | about 4 min | Not billed while the image loads |
| 3. Open | Instances page, "Open" button, then "Launch Application" under Jupyter Terminal | 2 min | The direct Jupyter address has a certificate the browser does not trust; the portal's tunnel link works. An assistant driving the browser cannot open or use pop-up windows: the account owner clicks "Open" and "Launch Application" once, closes the pop-ups, and the assistant then opens `<tunnel address>/terminals/1` in an ordinary tab |
| 4. Weights | `tmux new -d -s dl '... hf download ...'` for the three models | 16 min for 112 GB | Start this first; everything else can be done while it runs |
| 5. Code | Upload `ruleladder_*.zip` with the Upload button of the Jupyter file list (`<tunnel address>/tree/workspace`); `unzip`; `pip install --no-deps -e .` | 2 min | The assistant cannot upload files through the browser: this is the one manual step. `--no-deps` leaves the image's vLLM packages untouched; the harness needs only the `openai` client, which the image has |
| 6. Checks | `bash scripts/vast_pilot.sh preflight` | 1 min | |
| 7. Smoke | `bash scripts/vast_pilot.sh smoke` in tmux | 11 min | Read the table before going on |
| 8. Run | `bash scripts/vast_pilot.sh run` in tmux | see the pilot report | Models run one after another; 16 requests at once; a rerun skips saved replies |
| 9. Results | `/workspace/pilot_results.tar.gz`; download from the Jupyter file list | | |
| 10. End | Destroy the instance after the download has been checked | | A stopped instance still pays for its disk |

Typing in the Jupyter terminal from an automated browser: a line break in typed text is not sent as Enter; send the Return key separately. Terminal text cannot be read as page text; read it from a screenshot, and keep commands that print short.

## What the smoke test showed (MedGemma 2 E4B, 380 calls, vendor sampling)

- vLLM 0.35.0 accepted every flag of `scripts/run_vllm.sh` (`--revision`, `--dtype bfloat16`, `--tool-call-parser gemma4`, `--reasoning-parser gemma4`); no chat template file was needed for tool calls.
- No API errors. Tool calls were made and parsed. With thinking switched on, every reply carried thinking text and none was cut off at 16,384 tokens.
- **With thinking switched off, the model still wrote thinking text in most replies**, and 20 to 47 of 95 replies per arm used all 2,048 output tokens on it and returned no answer. The chat template was checked: with thinking off the prompt carries no `<|think|>` token, as the model card prescribes. See the pilot report for the decision taken.
- Speed: 1,391 output tokens per second in total at 16 requests in flight.

## The same smoke test on MedGemma 2 26B (380 calls)

- With thinking switched off: no thinking text in any of 285 replies, none cut off, 185 to 205 output tokens per reply, 2 replies without a JSON answer. Tool calls in 79 of 95 (calculator arm) and 74 of 95 (passage arm) replies.
- With thinking switched on: thinking text in 95 of 95 replies, none cut off, 1,862 output tokens per reply on average.
- So the thinking-while-off behaviour is specific to E4B.

## Decision taken for the pilot (to be confirmed for the main run)

The output limit of the arms without thinking was raised from 2,048 to 8,192 tokens for all three models (`MAX_TOKENS_STANDARD=8192`), so that E4B replies are not lost to the limit. The limit does not bind for the 26B model. Whether an E4B reply carried thinking text is recorded in each reply (`thought_trace`), so the main analysis can report it. The pilot was started at 16:29 with `MAX_TOKENS_STANDARD=8192 AUTO_STOP=1 bash scripts/vast_pilot.sh run`.

Confirmed by the investigator on 17 December 2026, 16:34: E4B is kept as it is, and the share of thinking-off replies that carry thinking text is reported.

Requests in flight: E4B ran with 16 (1,445 output tokens per second, GPU at 100%, 1.3% of the reply cache in use). At 17:22 the default on the instance was raised to 32 for the two 26B models, which had not started (`CONCURRENCY=32`). Compare their speed with the 26B smoke test (16 in flight) before choosing the value for the main run. Two models cannot usefully share the card: vLLM reserves about 90% of its memory for one model, and the card's computing power, not its memory, is what limits speed.

## After the pilot (version 1.5.1)

- `scripts/run_vllm.sh` now defaults to 8,192 output tokens without thinking and 32 requests in flight, so neither has to be set by hand. Speed at 32 in flight on the 26B models: 1,071 and 1,148 output tokens per second in total. E4B ran at 16; try 32 or 48 for the E4B models in the main run's smoke test, because they produce most of the tokens.
- The pilot's replies were scored again with version 1.5.1, whose parser reads a reply that holds its answer twice. Raw replies never need to be collected again for a parser change: the scorer reads them from their raw text.
- Automatic stop and download: with `AUTO_STOP=1` the instance stops as soon as the run ends, and a stopped instance needs new clicks before its files can be fetched. For the main run either download each model's results while the next model runs, or set `AUTO_STOP=0` and destroy the instance by hand after the download.
- Cost of the pilot: $6.75 in all (GPU 4.15 hours $4.87, disk $0.40, weights download 108 GB $1.44, upload $0.04).

## Short path for the main run (`scripts/vast_main.sh`, version 1.5.5)

1. Rent with the template (step 1), wait for "running", owner clicks Open and Launch Application once and closes the pop-ups.
2. Upload `ruleladder_v1.5.5_main.zip` (it holds the locked case file, which is not in the Git repository); `unzip`;
   `pip install --no-deps -e .`.
3. `bash scripts/vast_main.sh preflight`: checks access to the four models, the GPU, the disk, and that
   `data/vignettes_full.jsonl` matches the manifest and that all 14 passages are exact wording; then downloads the
   weights (about 125 GB).
4. `bash scripts/vast_main.sh smoke` (Gemma 4 E4B had never been served: about 10 minutes, on the pilot file only).
5. `tmux new -d -s main 'AUTO_STOP=1 bash scripts/vast_main.sh run'`. Models run one after another: MedGemma 2 26B,
   Gemma 4 26B, MedGemma 2 E4B, Gemma 4 E4B; 36,312 calls per MedGemma 2 model and 26,292 per Gemma 4 model. Each
   model's results are packed to `/workspace/<name>.tar.gz` as soon as it finishes, so they can be downloaded while
   the next model runs. `ONLY="main_medgemma2_26b main_gemma4_26b"` runs a subset; a rerun skips saved replies.
6. Progress: `bash scripts/vast_main.sh status`. Expected GPU time from the pilot's speeds: 5.3, 3.3, 15.5 and 2.6
   to 11.2 hours of generation, plus about 1.5 hours of downloads and loading.
