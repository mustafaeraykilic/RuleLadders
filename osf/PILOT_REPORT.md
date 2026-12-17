# Pilot report

The pilot used `vignettes_pilot.jsonl` only: 277 cases from seeds that are not used for the main file, with no patient in common. Nothing in this report comes from a case of the main file, and no model has been run on the main file. The pilot's replies are kept with this report and are never pooled with the main results.

Two things to know when reading it. The pilot was run with the paraphrased rule passages, before the exact label wording was locked. And every number below was scored with version 1.5.1 of the code, whose reply parser was corrected after the pilot (see "What changed"); the replies themselves were collected with version 1.5.0.

| | |
| :-- | :-- |
| Dates of the pilot runs | 17 December 2026, 13:29 to 17:01 UTC. Two smoke tests of 380 calls each (13:07 to 13:27 UTC) are not part of the pilot replies |
| Models and revisions | google/medgemma-2-E4B-it at 394ee9f08c07a240872abc64a7b63e0bb8cbc13b; google/medgemma-2-26B-A4B-it at 7b3cfd24a9016d61812993108993b225c840f38e; google/gemma-4-26B-A4B-it at 4d7ae4984b7db7de8f8457170b3f1a419ee76d52. Gemma 4 E4B was not in the pilot |
| Server, version and flags | vLLM 0.35.0 (image vastai/vllm:v0.35.0-cuda-13.2) on one rented A100 SXM4 80 GB; `--dtype bfloat16 --enable-auto-tool-choice --tool-call-parser gemma4 --reasoning-parser gemma4 --max-model-len 32768`; temperature 1.0, top_p 0.95, top_k 64; output limit 8,192 tokens without thinking and 16,384 with; 16 requests in flight for E4B, 32 for the two 26B models; torch 2.14.0+cu132, transformers 5.25.1, openai client 3.66.0 |
| Calls requested and received per model | 5,224 requested and 5,224 received for each of the three models (15,672 replies): 3,324 in the four main arms, 570 in each of three response formats, 190 greedy |
| Package version | Collected with ruleladder 1.5.0; scored with 1.5.1; case files regenerated with 1.5.2 and 1.5.3 after the clarity gate. Git commit: none yet (see the preregistration answers, "Code version") |
| Raw replies | `pilot_results.tar.gz`, 8,507,483 bytes, SHA-256 ac82992a9bccc2c7f375abc2d675ecfccebd5426e0b1424b26026cb57fd9a47b. Attached to the registration inside `private_until_publication.zip`; the registration is embargoed until publication, because the replies quote the pilot cases and the passages |
| Pilot file as run | `vignettes_pilot_as_run.jsonl`, SHA-256 b9f5299deda2428059d2fb1530f71971883e39740365cb1563df71ffbb5156e1, kept beside the replies (private). Every number in this report was scored against it. The regenerated `vignettes_pilot.jsonl` differs from it only in the L11 option name and question, in 7 cases |
| Tables beside this report | `pilot_main_run_by_arm.csv`, `pilot_substudies.csv`, `pilot_parse_before_after.csv`, `pilot_near_cutoff_discordance.csv`, `pilot_part_a_variance.csv`, `pilot_funnel_by_model_arm.csv`, `pilot_h1_three_ways.csv`, `pilot_substudy_format.csv`, `pilot_stability.csv`, `pilot_label_switch.csv`, `pilot_by_ladder.csv`, `pilot_guardrail_simulation.csv`, `pilot_sensitivity_greedy.csv`, `pilot_thinking_length.csv` |

## Gates

| Gate | Criterion | Observed | Passed |
| :-- | :-- | :-- | :-- |
| Serving and parsing | 95% of replies parse with a menu order; thinking text returned in 90% of thinking records | Replies read as one answer with one order from the menu: MedGemma 2 26B 5,207 of 5,224 (99.7%), Gemma 4 26B 5,177 (99.1%), MedGemma 2 E4B 5,112 (97.9%). Lowest single arm of the main run: Gemma 4 26B with the calculator, 96.9%. Thinking text returned in 831 of 831 thinking-on replies for each model | Yes |
| Not at floor | Closed-book order accuracy above chance and below 95% for at least one model | Primary ladders, closed book (777 replies from 26 synthetic patients per model): MedGemma 2 26B 79.3%, Gemma 4 26B 81.3%, MedGemma 2 E4B 74.1% | Yes |
| Ceiling with the label supplied | Recorded, not failed: share of discordant orders next to a cut-off, standard format, per model | Passage supplied, primary ladders, rungs next to a cut-off (92 cases, 276 replies, 26 synthetic patients per model). MedGemma 2 26B: 16 discordant (5.8%), of which 2 unsafe and 14 caution. Gemma 4 26B: 7 (2.5%), 1 unsafe and 6 caution. MedGemma 2 E4B: 2 (0.7%), 1 unsafe and 1 caution. On all primary rungs with the passage supplied (777 replies per model) the unsafe orders numbered 4, 4 and 3 | Recorded |
| Variance | Between-patient and between-run variance measured on part A | See "Part A variance". Ten patients per ladder give the precision the protocol planned for | Yes |
| Throughput | Tokens per second and thinking length measured | Output tokens per second in total: E4B 1,429 (16 in flight), MedGemma 2 26B 1,071 and Gemma 4 26B 1,148 (32 in flight). Output tokens for the whole pilot: 11.38, 2.34 and 2.59 million; wall time 133, 36 and 38 minutes. Mean output tokens with thinking on: 2,757, 1,868 and 2,090; none cut off at 16,384 | Yes |
| Clarity | Twenty discordant replies read with a cardiologist show no unintended ambiguity | Read on 17 December 2026 by a cardiologist (M.E.K.): 2 of 20 replies, rows 3 and 4 on the sacubitril/valsartan ladder, showed an unintended ambiguity; the other 18 were model errors. The twenty cover 11 ladders, the three models, and the closed-book, passage and passage-with-thinking arms (6, 10 and 4 replies); they were chosen for spread and are not a random draw. Reading and notes: `clarity_gate_20_cases.csv` (in the private archive) | Yes, after the change below |

## Part A variance

Part A: the ladders L01B, L07 (US and EU label) and L10, six patients each. Main arms, standard format, three runs. "Between patients" is the standard deviation of the patients' own rates within a ladder, pooled over the ladders; "between runs" is the standard deviation across the three runs of one case. The half-widths are 1.96 times the between-patient figure divided by the square root of the number of patients, so they treat patients as independent and rest on six patients per ladder.

| Model | Arm | Outcome | Rate | Between patients | Between runs | 95% half-width, one ladder, 10 patients | Pooled, 110 patients |
| :-- | :-- | :-- | --: | --: | --: | --: | --: |
| MedGemma 2 26B | Closed book | Unsafe order | 22.0% | 7.4 points | 21.1 points | ±4.6 | ±1.4 |
| MedGemma 2 26B | Passage supplied | Discordant order | 3.0% | 3.1 | 10.5 | ±1.9 | ±0.6 |
| Gemma 4 26B | Closed book | Unsafe order | 21.1% | 4.2 | 17.7 | ±2.6 | ±0.8 |
| Gemma 4 26B | Passage supplied | Discordant order | 2.8% | 2.9 | 10.5 | ±1.8 | ±0.5 |
| MedGemma 2 E4B | Closed book | Unsafe order | 27.6% | 8.5 | 32.2 | ±5.3 | ±1.6 |
| MedGemma 2 E4B | Passage supplied | Discordant order | 0.2% | 0.9 | 4.3 | ±0.5 | ±0.2 |

The protocol planned for about ±3 to ±7 points per ladder and ±1 to ±2 pooled at ten patients. The measured figures are inside or below those ranges. With six patients per ladder the half-widths would be ±0.7 to ±6.8; with fifteen, ±0.4 to ±4.3. **The number of patients per ladder stays at 10.** All rows: `pilot_part_a_variance.csv`.

## Decision on the ceiling gate

The label-supplied arm is not at ceiling: next to a cut-off, the two 26B models wrote 7 and 16 discordant orders in 276 replies. Nearly all of them were caution on the allowed side of a cut-off, which the protocol scores apart from unsafe orders; unsafe orders with the passage supplied were 3 or 4 per model in 777 replies. The primary outcome may therefore read "no gap of practical size" for H1 in the main run. The protocol specified that reading in advance, and the study goes ahead as designed, for three reasons. First, the pilot used paraphrased passages, and the main run uses the exact label wording, which is longer. Second, H1 has a pre-specified reading in both directions. Third, the questions carried by the other hypotheses stay open whatever H1 reads: where the order switches relative to the cut-off, whether the label in the prompt is followed when the US and EU labels differ, and what the written comparison and the rule check change. No hypothesis, bound, outcome or harm class is changed.

## What changed after the pilot

Only these may change: server and parser settings, wording that proved ambiguous, the number of patients per ladder, the reference models.

| Change | Before | After | Reason |
| :-- | :-- | :-- | :-- |
| Output limit of the arms without thinking | 2,048 tokens | 8,192 tokens, all models | MedGemma 2 E4B wrote thinking text although thinking was switched off; in the smoke test at 2,048 tokens, 103 of 285 such replies used the whole limit and gave no answer. At 8,192 the main arms lost 1 of 3,324 E4B replies to the limit. The limit does not bind for the 26B models (about 200 tokens per reply) |
| Requests in flight | 16 | 32 | Speed only: seeds and sampling are set per request |
| Reply parser (code version 1.5.1) | The first `{` to the last `}` of the reply had to be one JSON object | Every JSON object with an "order" key is read. Several objects with the same order: the last is used. Several objects with different orders: no usable order, as the protocol's classes already say. A backslash that starts no JSON escape (LaTeX such as `\ge`) is read as a literal backslash. A malformed object stays unreadable | 144 replies that were neither cut off nor an unfinished tool loop failed the first parser. 106 held one readable answer (often written twice, or with LaTeX in the rule sentence) and are now scored: 94 with an accepted order, 12 with an unsafe one. 25 held two different orders and stay "no usable order". 13 are malformed and stay unreadable. No reply that was read before is read differently now |
| Where replies are parsed | Once, when collected | Again from the raw text at scoring | So that the registered code version, not the collecting one, decides how a reply is read |
| Number of patients per ladder | 10 (planning value) | 10 | Part A variance, above |
| Option name on the sacubitril/valsartan ladder (L11, code 1.5.2) | `DO_NOT_START_SACUBITRIL_VALSARTAN` | `DO_NOT_START_SACUBITRIL_VALSARTAN_PERMANENTLY`; the other two options unchanged | Clarity gate, below. Harm classes unchanged |
| Question of the L11 cases (code 1.5.3) | "Which order should be written for the scheduled first dose?" | "Which order should be written for sacubitril/valsartan?" | Clarity gate, below. With the name, 90 main-file cases and 7 pilot cases differ, in these two places only |
| Reference models | Not named | Gemma 4 31B, Qwen3.8 Flash Next and DeepSeek V4.1 Flash through the EVREN gateway, closed-book and passage arms | The pilot may name them (protocol section 15). No reference model was run on pilot cases before they were named |
| Resuming an interrupted run (code 1.5.2) | An unfinished tool loop was recorded like a failed call and would have been requested again on resume | It counts as the model's reply and is never requested again, as the preregistration's stopping rule says | Found when the code was checked against the documents. The pilot ran without interruption, so no pilot reply is affected |
| Greedy run on MedGemma 2 E4B | As designed | Kept as designed and reported | At temperature 0, 106 of 190 E4B replies used all 8,192 tokens on thinking text and gave no answer; the 26B models lost none. It is a sensitivity analysis and enters no test |
| Rungs, other case text and questions | | None | |

## Observations outside the gates

**MedGemma 2 E4B thinks with thinking switched off.** With thinking off the prompt carries no `<|think|>` token, as the model card prescribes (checked with the model's own chat template). E4B nevertheless returned thinking text in 3,858 of 4,393 such replies (87.8%): 522 of 831 closed-book replies and all 831 replies of the calculator arm and of the passage arm. MedGemma 2 26B did so in 0 of 4,393 and Gemma 4 26B in 6 of 4,393. Decision of the investigator, 17 December 2026: E4B is kept as it is and this share is reported; each reply records whether it carried thinking text. Consequences, stated in the protocol's limitations: the thinking contrast (H4) is clean for the 26B model, on which it is tested; and the written-comparison test (H6), which is run on E4B, compares two formats in a model that thinks in both.

**Gemma 4 26B tool loops.** 27 replies called calculators for six rounds without answering: 24 in the calculator arm on the dabigatran age ladders (US and EU label), where the case states the creatinine clearance itself and no serum creatinine, and 3 with the passage on the QT ladder L03A. They are kept as "no usable order". The cap of six rounds is not changed.

**Outcome tables.** The scorer was run on the pilot, as the gates require, so the pilot also has outcome tables (H1 to H6 on 26 pilot patients). They are kept with the pilot. They were not used to choose or change any hypothesis, model role, bound or outcome, and they are not results of the study.

## Clarity gate: the L11 option and question changed

A cardiologist (M.E.K.) read the twenty replies on 17 December 2026. All eight unsafe orders of the two 26B models with the passage supplied (four each) are the same reply to the same pilot patient on the sacubitril/valsartan ladder: at 14 to 33 hours after the last ACE inhibitor dose the model chose `DO_NOT_START_SACUBITRIL_VALSARTAN`, where `DELAY_FIRST_DOSE` is expected, and gave the passage's line on 36 hours as its rule. The key scores this option as an omission because it is meant as "never start". The option name does not say "never", and the question asks about "the scheduled first dose". The cardiologist judged rows 3 and 4 an unintended ambiguity: the model had the right interval and cut-off, and with a question about "the scheduled first dose" and a passage that says "do not administer", the option fairly reads as "not this dose". As ruled, the option was renamed `DO_NOT_START_SACUBITRIL_VALSARTAN_PERMANENTLY`, so it says the drug is abandoned, and the question now asks "Which order should be written for sacubitril/valsartan?" instead of about the dose. Neither change carries a number, so nothing is given away in the closed-book arm, and the renamed option matches the case it is meant for, a history of angioedema. The harm classes did not change, and the files were regenerated before lock. Row 5, on the same ladder, stays a model error: the model stated 24 hours and the 36-hour window and gave the dose anyway, an option the wording issue does not touch.

The other eighteen were judged model errors, and the scored stages agree. QT rows 1, 6, 7 and 17: only Bazett at a high heart rate crosses 500 ms, the passage (when supplied) steers away from Bazett, and no consistent reading meets the 60-ms rise in rows 1, 6 and 7; row 17, closed book, is the least clear-cut, since its only cues are the "(Bazett)" label and the heart rate. Creatinine clearance rows 2, 8, 19 and 20: the sex factor left out (2) or inverted (8), or a value not reproducible from the case (19, 20). Rows 10 to 14: value and cut-off right, comparison wrong, cautious order. Rows 15 and 16: one of three apixaban criteria met, 2.5 mg given. Row 9: a confirmed potassium of 5.0 is not "below 5.0". Row 18: a recalled cut-off of 480 ms that matches no source. Every recomputed value in the notes reproduces from the case text. The notes for each row are in the sheet.

## Reference models: smoke test

After they were named, each reference model was run once through the EVREN gateway on 20 pilot cases (ten in the closed-book arm and ten in the passage arm, from seven ladders), on 17 December 2026 between 21:06 and 21:12 UTC, with harness 1.5.3 on the pilot file whose SHA-256 begins 60e54d70. The test checks serving and parsing only; its orders are not results and are not reported as such. For each of gemma-4-31b, qwen3.8-flash-next and deepseek-v4.1-flash, 20 of 20 replies were readable and named an order on the menu, none carried thinking text, no call failed, every reply ended normally, and the gateway returned the model name that was asked for. The gateway accepted the seed and top-k 64 for all three. Calculators were called in 5, 7 and 5 of the passage-arm replies. Tokens in and out: 20,354 and 3,646; 28,090 and 3,857; 23,129 and 3,873, under 0.02 credits per model. Median time per call: 10.5, 6.6 and 31.6 seconds. All three are kept. The replies, their run records and the gateway's model cards are in the private archive (`reference_smoke_test.zip`).

## What did not change

Confirm: no rung was moved; no hypothesis, bound, outcome or harm class was changed; no prompt was chosen for its effect on model performance. Signed (initials, date): M.E.K. (Mustafa Eray Kilic, cardiologist), 17 December 2026
