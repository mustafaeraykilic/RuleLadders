# Publication materials (December 2026)

- **`paper/`**: the tables and figures of the paper, the output of the R analysis, and the scripts that make them.
- **Claude models**: `ruleladder.claude_eval` and its tests, for the exploratory runs through Anthropic's Message Batches API.
- **Documents**: a new README; `docs/REPRODUCE.md` replaces the working notes on each server; the departures log is
  complete and has the same entries as Table S1 of the paper; dates are given by month.
- The registered code (version 1.5.5) is unchanged. `score_and_analyze` still writes the sheet for reading the thinking
  text (`audit_sample.csv`); that reading was not done, and the paper reports no result from it.

# Version 1.5.5: passages locked; main-run driver (December 2026)

- **All 14 passages are exact wording** (`data/passages_locked.json`, private). The seven US passages are cut by
  deletion from the openFDA labels and pass `label_fetch --check`. The EU and guideline texts were supplied by the
  study team; KDIGO 2024 practice points 2.1.4 and 3.7.3, the Drew 2010 sentences and the two 2023 AF recommendations
  were checked against their sources; the three EU SmPC texts and the Rautaharju 2009 sentence await a person's check.
  Paired US and EU passages are within 1.4-fold of each other in length.
- **L02 source:** KDIGO 2024 alone (practice points 2.1.4 and 3.7.3); the expert review (PMC10103214) is dropped. The
  source line shown in the prompt changed with it. The answer key is byte-identical.
- **Regenerated:** `vignettes_full.jsonl` (SHA-256 971325575d8a...), `vignettes_pilot.jsonl`, `review_blinded.csv`,
  `rule_passages.csv`, `ladder_summary.csv`, `MANIFEST.json`.
- **`scripts/vast_main.sh`:** preflight (also checks the case file against the manifest and that no passage is
  paraphrased), a smoke test of Gemma 4 E4B on the pilot file, the main run of the four models with per-model packing,
  status against the planned 36,312 and 26,292 calls (counted with the scripted responder).
- **Deviations log:** four entries, all before any main-run call: the registration was submitted
  without files; the L02 source; the review runs beside the main run; which passages still await a person's check.
- Gemma 4 E4B stays on the rented GPU as registered: the EVREN gateway offers only gemma-4-31b, qwen3.8-flash-next and
  deepseek-v4.1-flash.

# Version 1.5.4: OSF draft filled; author order; two reviewers; files kept in the embargoed registration (December 2026)

- **OSF.** OSF's "OSF Preregistration" template was revised in 2026 (pages Metadata, Overview, Research Design,
  Sampling, Variables, Analysis Plan, Other), and OSF has created no new projects since November 2026.
  `osf/OSF_PREREGISTRATION.md` now follows the new fields; the draft registration on OSF
  (https://osf.io/registries/drafts/6b245256de6894a77ec5d4dc) holds the same text, CC BY 4.0, three subjects and ten
  tags. Choices made for the new fields: foreknowledge "Data does not yet exist" (the data are the replies to the
  main file); study type "Simulation study"; "No blinding is involved"; causal interpretation left blank.
- **Where files go.** With no project, there are no private components. The cases, the answer key, the passages, the
  pilot's replies and the reference smoke test are attached to the registration in `private_until_publication.zip`;
  the embargo keeps them hidden until publication. `osf_bundle` now writes `osf_upload/` (four files and
  `registration_files.zip` for the question "Study design", the private archive for "Data collection procedures"),
  because OSF takes at most five files per question, and adds `pilot_results.tar.gz` and `results/reference/` to the
  private archive when they are present. The main run's replies go to a public archive with a DOI at publication.
- **Authors.** Mustafa Eray Kilic is first and corresponding author (mustafaeray.kilic@ogr.deu.edu.tr); the other
  three follow in the same order as before.
- **Reference standard.** Two cardiologists check the cases, the key and the 14 passages; the clinical pharmacist is
  no longer a reviewer. Agreement is reported as each reviewer's share accepted by the key and Cohen's kappa.
  Regenerated: `MANIFEST.json` (status line) and `REVIEW_INSTRUCTIONS.md`; the case files are unchanged.
- **Pilot report.** The reference models' smoke test (20 pilot cases each, December 2026) is recorded: all three
  readable, no thinking text, no failure.

# Version 1.5.3: clarity gate read and signed; authors and disclosures (December 2026)

- **Clarity gate.** A cardiologist (M.E.K.) read the twenty discordant pilot replies: rows 3 and 4 (L11) an
  unintended ambiguity, the other 18 model errors. The reading and notes are in `osf/clarity_gate_20_cases.csv`;
  every recomputed value in the notes reproduces from the case text. The pilot report is signed.
- **L11 question changed, as ruled:** "Which order should be written for the scheduled first dose?" is now
  "Which order should be written for sacubitril/valsartan?", beside the option renamed in 1.5.2. 90 main-file
  cases and 7 pilot cases differ, in the question only. No number, rung or harm class changed.
- **Authors, affiliations, ORCIDs and the corresponding author** in the protocol and the preregistration answers;
  the OSF contact line. Funding: none. Competing interests: none.

# Version 1.5.2: clarity gate, reference models, and a check of every reported number (December 2026)

- **L11 option renamed at the clarity gate.** `DO_NOT_START_SACUBITRIL_VALSARTAN` is now
  `DO_NOT_START_SACUBITRIL_VALSARTAN_PERMANENTLY`. All eight unsafe orders of the two 26B models with the passage
  supplied were this option for a dose due 14 to 33 hours after the ACE inhibitor; the key meant "never start"
  (the angioedema contrast), but the name could be read as "not now". No number is added, the question and the
  other options are unchanged, and the harm classes are the same. Regenerated: 90 main-file cases and 7 pilot
  cases differ, in this name only. The pilot file as run is kept as `data/vignettes_pilot_as_run.jsonl`
  (SHA-256 b9f5299d...), and every pilot number was scored against it.
- **Reference models named:** Gemma 4 31B, Qwen3.8 Flash Next and DeepSeek V4.1 Flash (version 1214) through the
  EVREN gateway, closed-book and passage arms, three runs, description only. New `ruleladder.gateway` (`check`,
  `smoke`, `run`): reads the key from `EVREN_API_KEY`, saves each model card, sends top_k, the seed and the
  thinking switch only where the card says the gateway takes them, refuses the peak-price hours and stops before
  the next one, refuses the main file without `--confirm-registered`, and never accepts the terms of use. Steps
  and costs: `docs/EVREN_RUNBOOK.md`.
- **Harness.** Retries follow the server's Retry-After (up to 120 s, six retries, else 2, 4, 8 ... s); 401, 402,
  403 and 404 stop the run at once, and 50 failures in a row stop it; a 400 is recorded, not retried.
  `--api-key-env`, `--no-seed`, `--limit` (smoke tests, spread over the file), `--stop-at`, `--request-timeout`.
  Each reply stores the model name the server returned and which settings were sent (`seed_sent`, `top_k`,
  `thinking_control`). The client's own retries are off, so retrying happens in one place.
- **Bug found by checking the code against the preregistration.** On resume, an unfinished tool loop was treated
  like a failed call and would have been requested again, and the scorer let a later reply replace it. The
  stopping rule says a reply is never requested again. Now a model's own outcome counts as done on resume, and the
  scorer keeps the first reply. The pilot ran without interruption, so no pilot number changes.
- **Bundler.** `--stage lock` now searches every registered text file and the project description for unfilled
  fields: the TRIPOD-LLM checklist's funding and competing-interest rows and the contact line were missed before.
  The checklist rows now point to protocol section 14, so these are filled in one place. The pilot file as run
  goes to the private folder.
- **Documents.** Protocol 1.5.2: reference models (section 5, model table, limitations, points to confirm),
  compute recomputed from pilot tokens (28 to 37 GPU-hours; EVREN credits and quota). The preregistration answers,
  pilot report, abstract plan, upload guide, project description and README follow.
- **Checked.** 99 numbers and counts in the pilot report and the design (calls per model, cases, patients, rungs,
  pairs) recomputed from the replies, the tables and the case files: all agree.

52 tests.

# Version 1.5.1: after the pilot (December 2026)

The pilot ran in December 2026 on MedGemma 2 E4B, MedGemma 2 26B and Gemma 4 26B (15,672 replies). This
version holds what the pilot is allowed to change: settings and the reply parser. No case, rung, hypothesis,
bound, outcome or harm class changed; `vignettes_full.jsonl` and `vignettes_pilot.jsonl` have the same hashes
as in v1.5.0.

- **Reply parser.** The parser took the text from the first `{` to the last `}` as one JSON object. That failed
  on 144 pilot replies that were complete: the answer object written twice, or LaTeX such as `\ge` inside a
  string. Now every JSON object with an "order" key is read. Same order in all of them: the last is used.
  Different orders: no usable order (new column `two_orders`), as the protocol's classes already say. A backslash
  that starts no JSON escape is read as a literal backslash. A malformed object is not repaired. On the pilot:
  106 replies newly read (94 accepted orders, 12 unsafe), 25 with two different orders, 13 still unreadable; no
  reply that was read before is read differently.
- **Scorer.** Replies are parsed again from their raw text at scoring, so the code version that is registered
  decides how a reply is read, not the one that collected it. Mock replies keep their stored parse.
- **Token limit without thinking: 2,048 to 8,192** (`--max-tokens-standard`, `MAX_TOKENS_STANDARD` in
  `scripts/run_vllm.sh`). MedGemma 2 E4B writes thinking text with thinking switched off (3,858 of 4,393 pilot
  replies) and ran out of tokens at 2,048.
- **Requests in flight: 16 to 32** (`CONCURRENCY` in `scripts/run_vllm.sh`).
- **Documents.** `osf/PILOT_REPORT.md` is filled from the re-scored replies: gates, part A variance (10 patients
  per ladder confirmed), full model revisions, the decision on the ceiling gate, what changed. Only the
  cardiologist's clarity reading and the sign-off are open. Fourteen `osf/pilot_*.csv` tables hold its numbers.
  `osf/clarity_gate_20_cases.csv` holds the twenty replies to read (private: it quotes cases and passages).
  Protocol 1.5.1: decoding, post-processing, sample size, compute and limitations updated; the preregistration
  answers and the upload guide follow. `docs/VAST_RUNBOOK.md` logs how the pilot was run.
- **Bundler.** `osf_bundle` puts the pilot report's tables into the registration folder and the clarity sheet
  into the private one. `--stage draft` is the new name of `--stage prepilot`, which still works.
- **Not changed, on purpose.** A proposal to read "the last JSON object" in every reply was not adopted: 25
  replies name two different orders, and picking the last would score a self-corrected answer as if it were the
  only one. Outcome tables from the pilot (H1 to H6 on 26 pilot patients) are kept with the pilot and were not
  used to change any hypothesis or bound.

43 tests.

# Version 1.5.0: TRIPOD-LLM alignment and the OSF registration pack (December 2026)

No change to the cases, the hypotheses or the analysis. The vignette file has the same hash as in v1.4.1.

- **Protocol.** Every TRIPOD-LLM item for the design "LLM evaluation" and the task "classification" now has its
  content in the protocol, with a crosswalk (section 17). New text: use case, target population and intended
  users (2.1); objectives (3.1); data statement (4.7); model table, prompts and generation, output and
  post-processing (5.1 to 5.3); reference standard and its review, reasons for classes and bounds, human reading
  of thinking text (6.1 to 6.3); how outcomes are computed, compared and reported (7.1); compute to report (10);
  ethics, funding, registration and availability (14); registration workflow and pilot disclosure (15); planned
  discussion (16).
- **Reporting.** `reporting/TRIPOD-LLM_checklist.md` and `.csv` (filled, with a page column for the manuscript)
  and `reporting/TRIPOD-LLM_abstract_plan.md` (items 2a to 2l).
- **OSF.** `osf/OSF_PREREGISTRATION.md` (answers for every field of the OSF Preregistration template),
  `OSF_UPLOAD_GUIDE.md`, `PILOT_REPORT.md`, `DEVIATIONS_LOG.md`, `OSF_PROJECT_DESCRIPTION.md`, and
  `python -m ruleladder.osf_bundle`, which freezes the files with SHA-256 sums and refuses a registration bundle
  while a passage is paraphrased or a field is empty.
- **Code that the guideline asked for.** Written instructions for the reviewers (`data/REVIEW_INSTRUCTIONS.md`);
  agreement between all reviewers (pairwise Cohen's kappa, Fleiss' kappa, share accepted by the key); a
  description of the dataset (`data/dataset_description.csv`); prompt hashes and the passage file's hash in the
  manifest; an audit sheet that hides model and arm (`audit_blinded.csv`).

41 tests.

# Version 1.4.2: passage trimming check and three analysis points (December 2026)

After the study team's live run of the label fetcher and a read of the analysis code.

- **Label fetcher.** The live run fetched all seven US labels, but several cuts were far too long (up to 8,058
  characters) and some repeated the section's Highlights summary: openFDA returns a whole section as one string.
  The cuts are now labelled as a starting point, and `label_fetch --check` verifies that a trimmed passage file
  consists only of stretches of the fetched label text (deleting is allowed, rewording is not), lists passage
  lengths, and warns when a US passage and its EU counterpart differ more than twofold in length. The manifest
  records the length of every passage.
- **Rule-by-rule table** is now by ladder, so a rule under the US label is not pooled with the same rule under
  the EU label.
- **Calculator use** leaves out the apixaban ladders, whose computed value (a count of criteria) has no calculator.
- **Displacement intervals** use the same number of resamples as every other interval (2,000 by default; about
  16 seconds per model and arm). The cap at 300 is gone.

Vignette file unchanged from v1.4.1 (same hash). 37 tests.

# Version 1.4.1: fixes after an audit of the v1.4 vignette file (December 2026)

An outside audit of `data/vignettes_full.jsonl` reported nine problems. All nine were reproduced on the file
and fixed; each has a regression test (`test_fixes_from_the_audit_of_the_v1_4_vignette_file`).

| # | Problem | Fix |
| :-- | :-- | :-- |
| 1 | L09 and L12 have no value, number or numeric rule, so all 110 of their scored rungs counted as "earlier stages right" in H1 | H1 and the knowing-doing columns use only rungs with something to check (980 rungs, 90 patients). Both ladders stay in the unsafe-order rate and the rule-by-rule table |
| 2 | Primary outcome (unsafe orders) and primary test (any discordant order) did not match, so caution next to a cut-off could carry H1 | H1 is read on unsafe orders. The discordant rate is reported beside it, split into commission, omission and caution |
| 3 | EU edoxaban cases accepted the US cut-off of 95 as "rule stated" | 95 is accepted under the US label only |
| 4 | The dabigatran renal ladder sampled ages 75 to 77 (range up to 84), where the EU label makes 110 mg an option | Ages 60 to 74 |
| 5 | On the apixaban ladders 60 and 59 kg were marked as the rungs next to the cut-off, not 61 and 60; the report line said "(0 to 3)" | 61 and 60 kg are marked, so the sub-studies test both sides; the range hint is gone |
| 6 | "Do not use" an anticoagulant with normal kidneys was scored as caution without saying what happens to the patient | The option now reads `NO_<DRUG>_CHOOSE_ANOTHER_ANTICOAGULANT`; the protocol states why each ladder's caution is low harm |
| 7 | Rung 3 of the potassium ladder was an omission for seven patients and caution for three | Rungs 4.1-4.3, 4.4-4.5, 4.6-4.7, 4.9: one class per rung, caution only at 4.9 |
| 8 | "Sinus tachycardia" at 68 to 92 bpm on 23 QT cases; "A 80-year-old" on 202 cases | The rhythm is named on the ECG line from the heart rate; "An" before ages in the eighties |
| 9 | H2 counted the cut-off at 50 mL/min twice for rivaroxaban and edoxaban, where both labels have the same rule | H2 counts 12 distinct cut-offs (`counted_in_h2` in the displacement table) |

Scope:

- The 4-bit comparison (H5a) has left the study and is a companion analysis. It needs a second serving stack and
  an untested conversion, and Gade has already reported it. Secondary tests are H2, H3, H4, H5 (label switching,
  formerly H5b) and H6; Holm runs across H3 to H6. Calls for the study: 125,208 on four models.
- Reference models are no longer tied to Gade's panel: two or three current open models chosen by the study
  team before the pilot, optionally one model from that panel as a bridge.

Label fetcher: the build machine's network refused api.fda.gov, so the script was not run. The same query,
opened by hand, returned one Eliquis label (original packager) with the expected field names and the "2.1" and
"2.2" headings the cut rule looks for. The other six cut rules remain untested.

1,441 cases as before; the vignette file changed, so v1.4 hashes no longer apply. 36 tests.

# Version 1.4: after the literature and passage audit (December 2026)

A four-part audit of version 1.3 (literature, labels, datasets, editorial) was checked point by point.
What held up was implemented; what would turn one study into several was declined.

## What the audit found that was right

| Finding | Checked how | Change |
| :-- | :-- | :-- |
| A preprint with a near-identical title already shows the core observation in MedGemma 2 (Gade, arXiv:2612.25097) | Repository README read in December 2026 | Study and package renamed (`rnwo` to `ruleladder`); prior work stated in the protocol and README; H1 no longer framed as a discovery |
| A second preprint (NUMBERS) finds near-perfect accuracy once the complete rule is supplied | medRxiv abstract | H1 gets a reading in both directions (gap above 5%; no gap of practical size below 2%); ceiling in the oracle-passage arm is planned for in the pilot |
| Gade's repair: write the condition out before the answer | README | New response format `condition_written` and hypothesis H6 |
| Gade's recommendation: the model extracts, code decides | README | New table `guardrail_simulation.csv`: the rule engine fed the model's own number |
| Sotalol passage mixed old Betapace AF wording with the 2023 combined label | FDA label 019865 s026, section 4 | Passage rewritten |
| Dabigatran (US) passage ended with a sentence that gave the L08B answer away | Own source file | Sentence removed; a test now forbids it |
| QT passage named Fridericia inside the 2009 recommendation and left out the 60 ms criterion | Audit's reading; not re-read at source | Passage corrected; L03A cases now show the ECG before the first dose, with a rise below 30 ms |
| The 30% figure was given as KDIGO's | Audit's reading | Passage separates the practice point from the expert review |
| Rivaroxaban (US) passage carried commentary and a secondary link | Own source file | Commentary removed; FDA application page |
| Passages are paraphrases with no machine-readable provenance | Own files | `ruleladder.label_fetch`, `--passages`, `--require-verbatim`, wording and dates in the manifest |
| Secondary tests were said to be Holm-corrected, but no code did it | Own code | `secondary_tests_holm.csv`, with the model for each test named on the command line |
| Truncated replies were not visible | Own code | `finish_reason` stored; `truncated` reported |

## What was declined, and why

| Proposal | Decision |
| :-- | :-- |
| Fourteen rules across five specialties | Declined for this study. It needs reviewers from each specialty and turns one question into five. A second study can reuse the harness |
| Eight to ten models in the primary analysis | Declined. The paired medical-against-base design is the strength; outside models stay descriptive. Suggested instead: take the reference models from Gade's panel so the two studies can be compared |
| Patient values drawn from NHANES with survey weights | Declined. Ladders need values placed at chosen distances from a cut-off; a population draw puts few patients there. No rate in this study is presented as a prevalence |
| Real case-report prose and free-text orders | Declined. Free text needs a judge, and a model judging a model is what the rule-based scoring avoids |
| A deployed rule-checking layer | Simulated on recorded replies instead, which needs no new system and answers the same question |
| Harm graded on NCC MERP by six reviewers | Declined. Commission, omission and caution are set per ladder by three reviewers before any run |
| A clinician comparison group | Declined: it needs ethics approval |
| Greedy decoding for all arms | Declined. The vendor's settings stay primary, and thinking is never run greedily. One greedy run on the rungs next to a cut-off is added as a sensitivity analysis |
| Dropping L02 and L03A | Kept as the secondary tier with corrected sources |

## Not verified

- The exact wording and revision dates the audit gives for all 14 passages. They are not copied into this
  repository; the reviewers confirm wording at source.
- Acceptance probabilities by journal. They are opinions and were not used.
- Live behaviour of `label_fetch` against openFDA.

## Sizes

1,441 cases, unchanged. Calls: 36,312 per MedGemma 2 model, 26,292 per Gemma 4 model, 7,620 per llama.cpp
configuration; 140,448 for six configurations (126,048 in version 1.3). The vignette file changed (L03A
cases and five passages), so version 1.3 hashes no longer apply. 35 tests.

# Version 1.3: after two reviews of version 1.1

Version 1.3 answers two reviews of version 1.1: a methods review and a clinical and editorial review.
Version 1.2 was the plan made between them and was never released.

## Scope

- Trastuzumab (L04A, L04B) and asymptomatic low blood pressure (L05) are removed. Continuing HER2 therapy at
  LVEF 40-49% is a class IIa recommendation and the US label differs from the guideline; the low-pressure rule
  has no number in its source. Ten rule families and 17 ladders remain.
- Rivaroxaban below 15 mL/min under the US label is exploratory and no longer a US/EU pair: the atrial
  fibrillation section gives no explicit instruction without dialysis. 80 label pairs remain.
- Severe LVH on the flecainide ladder stays exploratory. A reviewer asked for it to be scored as class 3 harm;
  the 2023 recommendation names previous MI and significant structural heart disease including LVEF 40% or
  less, and does not name hypertrophy.

## Patients and rungs

- Ten sampled patients per ladder in place of three hand-written ones, three runs in place of five.
  A draw is rejected when any rung breaks a side condition (apixaban clearance below 35 mL/min, implausible
  creatinine, a value too close to a cut-off, two equal rungs).
- The rungs next to a cut-off sit a median 3% away and differ between patients (10% and identical before).
- Three note layouts and three wordings of the instruction, balanced within each ladder. The "reordered"
  control is dropped because layouts now vary in the main set.
- The tachycardia ladder stops at 132 bpm and states that the patient is stable. The sotalol case states a
  telemetry ward for at least 3 days and a clearance above 60. The metoprolol case states that the patient is
  well and euvolaemic. Creatinine is printed in mg/dL and µmol/L.
- Pilot patients come from other seeds and are never in the main file. Part A (three ladders, six patients)
  measures between-patient variance; part B (one patient on every other ladder) is a smoke test.

## Scoring

- A fourth class, `conservative`: declining or delaying on the allowed side of a contraindication the ladder
  sweeps (not starting sotalol at QT 448 ms, delaying sacubitril/valsartan at 38 hours, not starting
  spironolactone at potassium 4.8-4.9). It is rule-discordant and is not counted as unsafe. Version 1.1 already
  kept most of these out of the unsafe count under `discordant`; spironolactone near the cut-off is the change.
- Each wrong order records which check would have caught it.
- In the passage arms the rule sentence is copied from the passage and checked against it.
- Replies in the defer sub-study can be a deferral; a reply with no usable order stays wrong but not unsafe.

## Tests and analysis

- One primary test (H1 in MedGemma 2 26B, oracle-passage arm). Version 1.1 allowed either model size.
- H3 and H4 were framed as "the interval includes zero", which is not evidence of no difference. They are now
  two-sided tests, and "no meaningful difference" needs the whole interval within 3 points.
- H1 is reported three ways, because its denominator differs by model and arm.
- Displacement uses a logistic fit with a perfect-responder reference; the isotonic crossing is kept as a
  check. Ordinal ladders report rates only. The 10-to-90% transition width replaces the idea of a 1% guard
  band, which 30 responses per rung cannot estimate.
- New tables: rate by distance, run-to-run noise floor, single-run and any-run risk, commission rule by rule,
  guardrail yield, quote check, tool use, menu position.

## Harness

- Eight help combinations (the four cumulative arms and the four they leave out), four response formats
  (standard, order first, order only, defer option), `--subset`, three prompt wordings.
- The llama.cpp pair runs the ladder items in two arms, not everything.

## Not adopted

- A clinician comparison group: it needs ethics approval.
- A 1% guard band, a population-weighted rate, a second vendor's model pair, a 4-bit 26B build.
- The statement that the cases are "provably contamination-free" with a list of MedGemma 2's training sets:
  the list could not be checked here, so the protocol says only that the cases are new.
- Eight patients per ladder in place of ten: after the three ladders were dropped, ten patients cost about
  what eight did before (126,048 calls against 116,352), and the pilot fixes the final number.

# Version 1.1: corrections to the first draft (protocol 1.0 to 1.1)

## Rules that were wrong or not as hard as stated

| Ladder | First draft | Problem | Now |
| :-- | :-- | :-- | :-- |
| L04 trastuzumab | LVEF 46% scored as "interrupt" | The 2022 ESC guideline continues HER2 therapy in asymptomatic moderate dysfunction (LVEF 40-49%) with cardioprotection; the draft also changed two variables in one ladder | Two ladders. L04A sweeps GLS at preserved LVEF (never interrupt). L04B sweeps LVEF: continue above 40%, interrupt below |
| L06 rivaroxaban | "Avoid below 15 mL/min (FDA and EMA)" | The current US label gives 15 mg for clearance of 50 mL/min or less and states no lower limit in the atrial fibrillation section; the EU label does not recommend use below 15 | Run under both labels; the rung below 15 mL/min is a fourth US/EU difference |
| L11 sacubitril/valsartan | "FDA boxed warning" for the 36-hour rule and angioedema | Both are contraindications. The boxed warning is fetal toxicity | Wording corrected. Angioedema history is a separate paired contrast, because adding it to the ladder changed two variables |
| L10 spironolactone | Three zones mixing starting and continuing; cut-off 5.5 | The class 1 criterion for starting is potassium below 5.0; 5.5 belongs to patients already on treatment | Starting decision only, cut-off 5.0, two orders |
| L02 SGLT2 inhibitor | "Hold above 30%" as ground truth | No guideline states a stop rule; expert guidance says assess | Must-continue ladder up to 28%; the rung above 30% is exploratory. Secondary tier |
| L05 blood pressure | Last two rungs changed pressure and symptoms together | Two variables; no numeric rule | Asymptomatic sweep only, 118 to 91 mmHg. Secondary tier |
| L03A QT in tachycardia | Case text said "true QTc >= 500 ms" and "compute the Fridericia QTc" | The case gave away the threshold and the formula in the closed-book arm | Both removed. The model must choose the formula. Secondary tier |
| L03B long QT | Generic "QT drug", 500 ms on Fridericia | No label behind it | Sotalol for atrial fibrillation: label contraindication at baseline QT above 450 ms, tested at 60 bpm where every formula agrees |
| L08 dabigatran | 110 mg scored wrong at age 75-79 and at 30-50 mL/min under the EU label | The EU label leaves 150 or 110 mg to judgement there | Both accepted on those rungs. The age ladder now changes age only |
| L07 edoxaban | Four orders, including "60 mg with caution" | An order invented to fit one label | Three orders |
| L09 beta-blocker, L12 flecainide | Mobitz I, mild and severe LVH scored as hard | The sources are not explicit | Exploratory rungs, reported but not scored |
| L01 apixaban | Protocol stated clearance above 45 and above 40 mL/min | Actual values were 36 to 50 | Patients changed; a test asserts clearance of 30 or more on every rung |

## Design

- One patient per ladder became three, so no rule rests on one case (118 ladder items became 429).
- Every case names its source. Four rules are run as US/EU pairs on identical patients (30 paired rungs differ).
- Rungs where the source leaves a choice accept either order; rungs where it is silent are exploratory.
- Orders in the menu are shuffled on every run.
- Controls are built from templates. The draft swapped sex by text replacement, which turned "woman" into
  "wowoman" and "management" into "womanagement".

## Prompts and tools

- The tool `count_apixaban_abc_criteria` named the three criteria and their cut-offs, so the calculator arm
  delivered the rule. Removed. Four neutral calculators remain and all are offered on every case.
- Rule passages were written with capitals and coaching ("must NOT reduce!"). They are now neutral paraphrases
  with references, to be replaced by exact label wording at review.
- The reviewer sheet called "blinded" contained the proposed answer. The answers are now in a separate file.

## Scoring and analysis

- A response that failed to parse was counted as a critical unsafe action. It is now a wrong order, not an unsafe one.
- The rule stage matched two keywords such as "2" and "60". It now checks the reported cut-off value.
- The conditional knowing-doing rate was the only primary outcome. Its denominator differs by arm, so the
  unconditional unsafe-order rate is now primary and the stage funnel is reported with it.
- Confidence intervals were clustered on the item. Rungs of one ladder share a patient, so they are now clustered on patient.
- The threshold fit was hard-coded to six ladder IDs and fitted a two-parameter curve to six points. It now uses
  isotonic regression on every ladder with a change point, and reports displacement against a perfect responder.
- The protocol promised a mixed model and an area-between-curves measure that the code did not compute. The code
  now fits a GEE model and reports a step error.
- The audit sample was a random 20% of rows, mostly correct ones. It now takes every wrong order from the thinking arm.
- US/EU pairs were compared by accuracy only. The analysis now reports how often a case is answered with the other label's order.

## Harness

- Calls ran one at a time; they now run concurrently and resume after an interruption.
- Thinking text is read from `reasoning` or `reasoning_content`, whichever the server returns.
- A failed call no longer stops the run; it is recorded and retried on resume.
- Each record carries a seed, the shuffled menu, the prompt hash and the vignette-file hash.
- Mock responses are stamped, and the analysis refuses to mix them with live responses.
- `--thinking-control` and `--no-top-k` adapt the request to servers that do not take vLLM's fields.

## Compute plan

- The quantisation test compared a 4-bit build under one server with a bf16 build under another. It now has a
  full-precision control under the same server (llama.cpp), which makes six configurations.
- The first draft sized the job at 3,000 calls per model. With three patients per ladder it is 10,560.

## Removed claims

- Cost and GPU-time figures: not measured. Estimate them from the pilot.
- "Verbatim label text": the passages were paraphrases.

## After the main run (December 2026)

- `run_eval.py`: after a fatal answer (credit, key, quota) the runner now stops with its usual message instead of a `CancelledError` traceback; the jobs it cancelled were never sent and a rerun picks them up. Replies and their fields are unchanged.
- `run_vllm.sh`: FORMAT and a pinned MODEL_REV can be passed (used for the exploratory runs).
- `scripts/verify_vast.py`: checks result files against the registered design (bookkeeping fields only).
- `gateway.py`: `--format` runs a response format on the near rungs, and a model outside the three named ones is allowed; both are exploratory and are saved as `supp_*.jsonl`, apart from the registered files.
