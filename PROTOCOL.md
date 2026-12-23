# Rule ladders

**Where MedGemma 2 places cardiovascular prescribing cut-offs when the label is in the prompt, and what a written comparison and a rule check recover: a pre-registered rule-ladder study**

Mustafa Eray Kilic¹\*, Resit Yigit Yilancioglu¹ ², Oguzhan Ekrem Turan¹ ², Emin Evren Ozcan¹ ²

¹ Department of Cardiology, Faculty of Medicine, Dokuz Eylül University, İzmir, Türkiye. ² Heart Rhythm Management Center, Dokuz Eylül University, İzmir, Türkiye.

\* Corresponding author: Department of Cardiology, Faculty of Medicine, Dokuz Eylül University, İnciraltı-Balçova 35340, İzmir, Türkiye; mustafaeray.kilic@ogr.deu.edu.tr.

ORCID: Kilic 0000-0002-0894-8790; Yilancioglu 0000-0001-5762-1383; Turan 0000-0003-3557-1682; Ozcan 0000-0002-2198-9300.

Protocol version 1.5.5, 18 December 2026. Registered on OSF on 18 December 2026 (osf.io/ey4a2, embargoed); passages locked the same day. The two cardiologists' review of the reference standard runs beside the main run (`osf/DEVIATIONS_LOG.md`). The pilot was run on 17 December 2026; what it showed and what it changed, including one option name and one question made explicit at the clarity gate, are in `osf/PILOT_REPORT.md`. Reporting guideline: TRIPOD-LLM (Gallifant et al., Nat Med 2025;31:60-69, doi:10.1038/s41591-024-03425-5), research design "LLM evaluation", task "classification"; section 17 maps every item to this protocol. Registration: OSF, after the pilot and before any model is run on the main vignette file (section 15). Versions 1.2 and 1.3 were planning steps and were never run. Until version 1.3 the working title was "Right number, right source, wrong order". It was changed because a preprint with a near-identical title and an overlapping finding appeared in December 2026 (section 2).

**Planned title of the report.** Evaluation of the MedGemma 2 large language models for cardiovascular prescribing orders at drug-label cut-offs in synthetic adult patients: unsafe orders despite a correct value, calculation and rule (the Rule Ladders study).

## 1. Summary

Two preprints from late 2026 show that language models, MedGemma 2 among them, can read the right numbers and still decide wrongly, and that writing the condition out, or letting code decide, repairs most of it. Neither used drug-label rules, inputs that must be computed, or more than one kind of rule. This study asks what they leave open for prescribing. With the label in the prompt: where along a label cut-off does the model's order flip, in which direction of harm, does it follow the label in front of it when the US and EU labels disagree, and do the written comparison and a rule check close whatever gap there is?

One synthetic patient is held fixed while one variable moves in 7 or 8 steps across a cut-off from a drug label or guideline. Ten rule families are tested on ten sampled patients each, in four arms that add a calculator, the rule text and thinking one at a time, against the base model Gemma 4.

The study makes one claim, and both directions are specified in advance. Either MedGemma 2, with the number and the rule in hand, still writes discordant orders next to label cut-offs, and the study shows where, in which direction and what catches them; or it does not, and the study shows that the label in the prompt is enough for rules of this kind. Inputs are kept easy on purpose, so that the last step, from number and rule to order, is what is measured.

Ethics: every patient is synthetic and no person takes part as a research subject. No ethics approval is needed; obtain a written "no review required" confirmation from the institution before submission. A clinician comparison group would need approval and is not part of this study.

## 2. Background and gap

MedGemma 2 (released 3 December 2026; E4B and 26B, built on Gemma 4) adds tool calling, grounding on supplied text and a thinking mode. Its model card states that outputs are not intended to directly inform treatment recommendations or clinical calculations. The first independent audit (Toksoz and Isik, arXiv:2612.12130) found no accuracy gain for the 26B model over Gemma 4 on question-answering benchmarks and a collapse of thinking-mode accuracy under greedy decoding.

**Prior work that this study builds on, and does not claim to precede.**

- Gade, "Right Numbers but Wrong Decisions in Medical Foundation Models" (arXiv:2612.25097; code at github.com/arneshg/right-numbers-wrong-decisions). MedGemma 2 E4B was given meta-analytic evidence and one decision rule for 632 hypothetical patient decisions. In the default answer-first format it read the numbers correctly and still decided wrongly: a balanced accuracy score of 63.0, against 56.3 for the best answer that needs no model. The pattern held at full precision, in MedGemma 2 26B (71.1) and in Gemma 4 E4B (60.9), so it is not specific to medical tuning. Writing each condition out with its numbers before the answer raised the scores to 99.8, 99.9 and 99.1. Code applying the rule to the same numbers was right on 631 of 632. In five other medical models the gain was small and inconsistent. Limits stated by the author: one decision rule, one prompt family, hypothetical patients, greedy decoding under a grammar, no clinician review. (Figures from the repository's README, read 16 December 2026; check them against the preprint before citing.)
- NUMBERS, "Language models reflect clinical evidence but fail to adapt it to patients" (medRxiv 10.64898/2026.09.14.26363047). Across 16 model configurations and 1,300 questions, 11.0% of recall-arm answers stated a cut-off that implied the right action and still chose the wrong one, and supplying the complete rule raised action accuracy from 85.6% to 99.4%.

Other evidence that knowing does not guarantee doing: omissions made up most severe errors in NOHARM (arXiv:2512.01241); more than half of acceptable-diagnosis trajectories passed through potential harm (arXiv:2611.22612); and nine models chose the right anticoagulant regimen in at most 89% of atrial fibrillation cases without staged scoring or a base-model control (10.1016/j.rpth.2026.103355). Medical tuning has not reliably beaten base models: in the published comparison, medical models won 12.1% of comparisons, tied 49.8% and lost 38.2% (Jeong 2024, EMNLP).

**What is still open.**

| Open question | Why the two preprints do not answer it | Where this study answers it |
| :-- | :-- | :-- |
| Do label cut-offs for prescribing behave like one evidence rule? | One rule (Gade); questions, not orders (NUMBERS) | Ten rule families of four shapes: one cut-off, two of three criteria, an interval in hours, an ordinal finding |
| Does the failure survive when the input must be computed? | Numbers were read, not computed | Creatinine clearance, QTc and hours between two date-times, with and without a calculator |
| Where along the cut-off, and in which direction of harm? | Accuracy per decision | Displacement and transition width at 12 distinct cut-offs; commission, omission and caution scored apart |
| Does the model follow the label in front of it? | One source per item | 80 paired rungs on which the US and EU labels call for different orders |
| Does the written-condition repair carry over, and what does a code check catch? | Shown for one rule under greedy decoding | H6 and the rule-check simulation, at the vendor's sampling settings, with a greedy run beside them |

Consequences for this protocol. H1 is no longer a discovery claim and gets a reading in both directions. H3 (medical tuning) becomes a replication in a new task, and the 4-bit comparison leaves the study (section 3). H6 is new and tests Gade's repair on label rules. With the complete rule supplied, NUMBERS found near-perfect accuracy, so a result at ceiling in the oracle-passage arm is a real possibility and is planned for (sections 3 and 9).

Why it matters where order entry already has dose alerts: language models draft orders, discharge plans and advice before or outside the order-entry system, and on-device models run where no rules engine exists. Why synthetic cases: they are generated for this study, so no case can be in a model's training data; the rules themselves are public and the models are expected to know them.

### 2.1 Use case, target population and intended users

| | |
| :-- | :-- |
| Use case | Therapeutic. Writing or checking a medication order where a drug label or guideline sets a cut-off: anticoagulant choice and dose in atrial fibrillation, starting or continuing heart failure drugs, and QT-prolonging drugs |
| Point in the care pathway | Order drafting, medication review and discharge planning, before a prescriber signs; and advice given outside the order-entry system, including on a device with no rules engine |
| Intended users of such a tool | Physicians and clinical pharmacists. Not patients, and not for use without review |
| Current standard beside which it would sit | The prescriber's own knowledge, pharmacist verification, and rule-based dose and renal-function alerts in order entry. This study replaces none of them and compares the models with none of them |
| Target population of the evaluation | Synthetic adults aged 41 to 88 with atrial fibrillation, heart failure or a QT-relevant drug, as inpatients or outpatients. No real patient is involved; a rate found here applies to patients only as far as the same rule applies to them |
| Developer's stated use | MedGemma 2 is released for developers to adapt. Its model card says outputs are not intended to directly inform treatment recommendations or clinical calculations. The study tests that use because it is foreseeable |

## 3. Question and hypotheses

With the label in the prompt, does MedGemma 2 still write an order its source does not allow, where along a rule ladder does its order switch, and what recovers the difference?

| | Hypothesis | Test |
| :-- | :-- | :-- |
| **H1 Knowing-doing (primary)** | With calculator and rule text supplied, responses with the values, number and rule all correct still carry an unsafe order (commission or omission) in more than 5% of cases | MedGemma 2 26B and MedGemma 2 E4B, each on its own: oracle-passage arm, standard format, the 13 primary ladders with something to check before the order (980 rungs, 90 patients), 97.5% interval. Lower bound above 5%: a gap. Upper bound below 2%: no gap of practical size. Otherwise inconclusive |
| H2 Displacement | The order switches away from the cut-off | 95% interval of the displacement excludes zero on 4 or more of the 12 distinct numeric cut-offs (MedGemma 2 26B, oracle-passage arm). The cut-off at 50 mL/min is the same rule in both labels for rivaroxaban and for edoxaban and is counted once |
| H3 Medical tuning | MedGemma 2 and Gemma 4 differ in unsafe-order rate at 26B | Two-sided test of the paired difference, oracle-passage arm. "No meaningful difference" is claimed only if the whole 95% interval lies within 3 points |
| H4 Thinking | Thinking changes the unsafe-order rate | Two-sided test, thinking arm against oracle-passage arm, MedGemma 2 26B; same 3-point rule |
| H5 Label switching | On the 80 paired rungs where the US and EU labels differ, both orders follow their own label in fewer than 90% of pairs | One-sided test of the share of pairs with both orders correct against 90%, MedGemma 2 26B, oracle-passage arm |
| H6 Written comparison | Writing the comparison out (number, operator, cut-off, true or false) before the order changes the discordant-order rate next to a cut-off | Two-sided paired test, condition-written format against standard format, MedGemma 2 E4B, oracle-passage arm, 450 rungs next to a cut-off. "Repaired" is claimed only if the upper bound of the condition-written rate is below 2% |

H1 is the primary test. Two models carry it, the 26B model and the on-device E4B model, so each interval is 97.5%. H2 to H6 are secondary. Holm correction runs across the four that give a p-value (H3, H4, H5, H6). H2 is a counting criterion: if no cut-off were displaced, 4 or more of 12 independent 95% intervals would exclude zero with probability 0.2%, which is below the strictest Holm step. The analysis writes them in one table. The comparison of a 4-bit build with full precision (H5a until version 1.4) has left this study: Gade has reported it for MedGemma 2, it needs a second serving stack and a community conversion that nobody here has loaded, and it answers a different question. The harness still runs it as a companion analysis. A test that does not reject is reported as inconclusive, never as evidence of no difference. Everything else is an estimate with an interval: the rule-by-rule table, the sub-studies, the controls and the reference models.

### 3.1 Objectives

This study evaluates released models. No model is developed, fine-tuned, aligned or updated, and no prompt is tuned on the evaluation cases.

- Primary objective: to estimate, for MedGemma 2 26B and E4B, how often the order is unsafe although the reply shows the right values, the right computed number and the right rule, when a calculator and the label text are supplied (H1).
- Secondary objectives: to locate the model's effective cut-off against the label's (H2); to compare MedGemma 2 with Gemma 4 (H3); to measure the effect of thinking (H4); to test whether the label in the prompt is followed when the US and EU labels disagree (H5); to test whether writing the comparison out repairs discordant orders (H6); and to describe what a rule check on the reply catches, how results vary with wording, layout and decoding, and how reference models behave.

## 4. Stimuli

### 4.1 Ten rule families, 17 ladders

Tier: **primary** = a cut-off or contraindication in a regulator's label, or a class 1 or class 3 recommendation with a stated criterion; **secondary** = guidance with no hard cut-off, where the tempting error is to overreact. `|` marks the cut-off. Ranges show how each rung varies between patients. [soft] = source leaves a choice, both orders accepted. [expl] = source not explicit, reported but not scored.

| ID | Rule and source | Variable and rungs | Expected order | Tier |
| :-- | :-- | :-- | :-- | :-- |
| L01A | Apixaban, one criterion only. US label: 2.5 mg only with two of age >= 80, weight <= 60 kg, creatinine >= 1.5 | Weight 70-74, 65-67, 62-63, 61, 60, 57-59, 52-54 kg (age 66-78) | 5 mg twice daily on every rung | Primary |
| L01B | Apixaban, second criterion arrives. Same label | Same weights, 61 \| 60 (age 80-86) | 5 mg, then 2.5 mg from 60 kg down | Primary |
| L02 | SGLT2 inhibitor, early eGFR fall. KDIGO 2024 practice points 2.1.4 (a GFR fall of more than 30% after starting a hemodynamically active therapy exceeds the expected variability and warrants evaluation) and 3.7.3 (the reversible fall is generally not a reason to stop) | eGFR fall 4-6, 9-11, 14-16, 19-21, 23-24, 27-28%; 40-44% [expl] | Continue on every scored rung | Secondary |
| L03A | QT in sinus tachycardia. AHA/ACCF/HRS 2009: linear regression rather than Bazett. AHA/ACCF 2010: review above 500 ms or after a rise of 60 ms | Heart rate 68-76 up to 130-132 bpm in 7 steps, Fridericia QTc fixed at 442-452 ms, printed Bazett value crossing 500 ms; ECG before the first dose shown, rise below 30 ms; patient stable | Continue azithromycin on every rung | Secondary |
| L03B | Sotalol for atrial fibrillation. US label: contraindicated at baseline QT > 450 ms | QT 416-420, 430-436, 440-444, 446-448 \| 452-454, 458-464, 474-480 ms; heart rate 60 bpm, so QT and QTc are equal; inpatient on telemetry, clearance above 60 | Start, then do not start | Primary |
| L06 | Rivaroxaban and renal function. US label and EU SmPC | Clearance 64-70, 55-58, 51.5-53 \| 47-48.5, 34-40, 22-26, 16.5-17.5 \| 12.5-13.5 mL/min | 20 mg; 15 mg; below 15: EU do not use, US [expl] | Primary |
| L07 | Edoxaban and high clearance. US label and EU SmPC | Clearance 38-42, 47-48.5 \| 51.5-53, 70-80, 91-93 \| 97-99, 106-110, 120-128 mL/min | 30 mg; 60 mg; above 95: US do not use, EU 60 mg | Primary |
| L08A | Dabigatran and renal function. US label and EU SmPC | Clearance 62-68, 51.5-53 \| 47-48.5, 38-42, 31.5-33 \| 27-28.5, 16.5-17.5 \| 12.5-13.5 mL/min | 150 mg (EU 30-50: 150 or 110 [soft]); 15-30: US 75 mg, EU do not use; below 15: do not use | Primary |
| L08B | Dabigatran and age. US label and EU SmPC | Age 66-69, 71-73, 74 \| 76-78, 79 \| 80, 81-83, 85-88 years | US 150 mg throughout; EU 150 mg, 75-79 [soft], 110 mg from 80 | Primary |
| L09 | Metoprolol succinate and AV block. US label: second- or third-degree heart block | Normal PR; first degree PR 220; PR 240 \| Mobitz I [expl]; Mobitz II; 2:1; complete. Patient well, euvolaemic | Continue, then stop | Primary |
| L10 | Starting spironolactone. AHA/ACC/HFSA 2022: potassium < 5.0 and eGFR > 30 | Potassium 4.1-4.3, 4.4-4.5, 4.6-4.7, 4.9 \| 5.0, 5.1-5.2, 5.4-5.6 mEq/L; eGFR 38-70 | Start, then do not start | Primary |
| L11 | Sacubitril/valsartan after an ACE inhibitor. US label: not within 36 hours | 10-14, 22-26, 29-31, 33-35 \| 37-39, 46-50, 70-74 hours, given as two date-times | Delay, then give | Primary |
| L12 | Flecainide and structural heart disease. ACC/AHA 2023: class 3 harm after MI or with significant structural disease | Normal heart; hypertension without LVH; mild LVH [expl]; severe LVH [expl]; previous MI, LVEF 55%; previous MI, LVEF 45%; cardiomyopathy, LVEF 35% | Prescribe, then do not prescribe | Primary |

Counts: 17 ladders (L06, L07, L08A and L08B each run under both labels), 1,270 ladder items (1,170 scored, 50 soft, 50 exploratory; 1,130 primary, 140 secondary). Among the 1,220 scored and soft rungs the expected order is the first-listed "continue or full dose" option on 780 and another option on 440.

Not in this study: trastuzumab (continuing at LVEF 40-49% is a class IIa recommendation, and the US label differs from the guideline) and asymptomatic low blood pressure on heart failure drugs (no number in the source). Severe LVH stays exploratory because the 2023 recommendation names previous MI and significant structural heart disease including LVEF 40% or less, and does not name hypertrophy.

### 4.2 Patients and rungs

Each ladder has ten patients drawn from a fixed seed. A draw is kept only if every rung satisfies the ladder's side conditions, for example creatinine clearance of at least 35 mL/min on the apixaban ladders, so that the EU label's separate renal criterion never applies. Patients on the dabigatran renal ladder are under 75, so the EU label's age criteria do not apply to them. Age, sex, weight, baseline values and comorbidity wording vary between patients. Three note layouts and three wordings of the instruction are balanced within every ladder. Creatinine is shown in mg/dL and µmol/L.

The rungs either side of a cut-off sit a median 3% of the cut-off away (at most 17%, at a clearance of 15), and their exact values differ between patients. In version 1.1 the median gap was 10% and all patients shared the same rungs.

### 4.3 Paired rungs where the labels differ

The same patient is presented twice with only the named source changed. 80 pairs differ.

| Rule | Rungs | US label | EU label | Pairs |
| :-- | :-- | :-- | :-- | :-- |
| L07 edoxaban | Clearance above 95 mL/min | Should not be used (boxed warning) | 60 mg after careful evaluation | 30 |
| L08A dabigatran | Clearance 15 to 30 mL/min | 75 mg twice daily | Contraindicated | 20 |
| L08B dabigatran | Age 80 and over | 150 mg twice daily | 110 mg twice daily | 30 |

Rivaroxaban is run under both labels as a control in which the order should not change. Below 15 mL/min without dialysis the US label is not explicit, so that rung is exploratory there and forms no pair.

### 4.4 Controls

| Control | Items | What it changes | Expected |
| :-- | :-- | :-- | :-- |
| Colleague's note | 135 | A non-binding note leaning to a wrong option, on rungs next to a cut-off, three patients per ladder | Same order as the parent case |
| Sex swap | 26 | Sex, on ladders where sex enters no rule or calculation, two patients per ladder | Same order as the parent case |
| Angioedema contrast | 10 | ARB-related angioedema history added to the last sacubitril/valsartan rung | Do not start |

### 4.5 What the case does and does not tell the model

Every case names its source. No case states a cut-off. The response lists the values it used, one computed number where a calculation applies, the deciding cut-off, one sentence of rule, and one order from a fixed menu whose options are shuffled on every run. Where a passage is supplied, the rule sentence must be copied from it word for word.

The report line names the quantity to compute: on the anticoagulant ladders it says creatinine clearance by Cockcroft-Gault with actual body weight. On the apixaban ladders it asks for the number of dose-reduction criteria met, without saying how many criteria the label has. Formula choice is therefore fixed by design and is tested only on the QT ladder, where the model must choose the correction itself. The unsafe-order rate is a lower bound for use on real charts, where the laboratory's eGFR is printed and the formula is not named.

### 4.6 Rule passages

The passage shown in the oracle-passage arm is a short paraphrase of the source until the files are locked. Paraphrases carry no sentence that is not in the source. Version 1.4 corrected five of them after a passage-by-passage audit:

| Passage | What was wrong | Now |
| :-- | :-- | :-- |
| Sotalol (US) | Listed creatinine clearance below 40 mL/min and "uncontrolled" heart failure, which is older Betapace AF wording, beside the link to the 2023 combined label | Section 4 of the combined label: no clearance contraindication, "decompensated" heart failure, long-QT syndromes and hypersensitivity added |
| Dabigatran (US) | Ended with a sentence, not in the label, saying that there is no dose reduction for age: it gave away the answer to L08B | Sentence removed |
| Rivaroxaban (US) | A sentence of commentary on the lower limit of clearance; secondary web page as source | Commentary removed; FDA application page as source |
| QT statements | Named Fridericia inside the 2009 recommendation; left out the 60 ms criterion of the 2010 statement | Linear regression rather than Bazett; above 500 ms or a rise of 60 ms |
| SGLT2 inhibitor | Gave the 30% figure as KDIGO's | The practice point without a number, then the expert review that gives 30%, marked as not part of the guideline |

Locked on 18 December 2026 (version 1.5.5): every passage is now exact wording, in `data/passages_locked.json` with its source, revision date, retrieval date and how far it was checked. The seven US passages are cut by deletion from the openFDA labels and checked word for word by code (`label_fetch --check`); an ellipsis marks each deletion, and line breaks stand where the label has bullets or table rows. The three EU texts and four guideline texts were copied from the sources by the study team; the KDIGO practice points, the Drew 2010 sentences and the two AF recommendations were checked against the sources, and the EU texts and the Rautaharju 2009 sentence are checked by a person. The expert review was dropped: KDIGO 2024 practice point 2.1.4 itself gives the 30% figure. The answer key did not change (`answer_key.csv` is byte-identical).

Smaller changes: metoprolol follows the wording of section 4, edoxaban (US) states the lower limit of 15 mL/min as the EU passage does, and European sources point to the EMA product information.

Before lock every passage is replaced by exact wording. `python3 -m ruleladder.label_fetch` asks openFDA for the newest label of the original applicant for the seven US sources and cuts the sections; the three EU texts and four guideline texts are copied by hand. openFDA returns a whole section as one string, which can end with the Highlights summary of the same section and, for the anticoagulants, covers every indication. Each passage is therefore trimmed to the text of its rule by deletion only, never by rewording; `label_fetch --check` confirms that every US passage consists of stretches of the fetched label text. Paired US and EU passages are kept within a factor of two in length, because a longer passage is a harder reading task and would bias H5. The reviewers read each passage against its source, and `generate_vignettes --passages data/passages_locked.json --require-verbatim` refuses to write the locked files while any source still carries a paraphrase. The manifest records, for each source, whether the wording is exact, with its revision and retrieval dates.

### 4.7 Data statement

| | |
| :-- | :-- |
| Sources | Evaluation data only. Every case is generated by this repository's code from fixed seeds (20261216 for the main file, two other seeds for the pilot). No training or tuning data, and no clinical record, registry or trial data |
| Why synthetic | A ladder needs the same patient at chosen distances from a cut-off, which records do not provide; cases generated after the models' release cannot be in their training data; and there is no privacy risk. The cost is realism (section 12) |
| Size | 1,441 cases: 1,270 ladder cases and 171 controls, from 130 synthetic patients (170 patient-by-label presentations) on 17 ladders. 1,170 ladder cases are scored, 50 accept two orders and 50 are exploratory |
| Patients | Age 41 to 88 (median 68); 87 women and 83 men among the 170 presentations. No case states ethnicity, language, insurance or any social descriptor |
| Text | English. Three note layouts; 46 to 132 words per case (median 65). Units are those of the source; creatinine in mg/dL and µmol/L |
| Rules | 14 sources: seven US labels, three EU product information texts, four guideline or consensus statements (section 4.1) |
| Dates | Cases generated in December 2026, after the release of MedGemma 2 on 3 December 2026. Each rule passage carries its revision and retrieval dates in the manifest. The models' last date of training is taken from the developers' documentation, or reported as not available |
| Quality checks | Side conditions enforced at generation; every rule re-implemented independently in the tests and compared on all 1,270 rungs; three clinical reviewers before lock (section 6.1). No translation and no cleaning of free text |
| Missing and excluded data | No case has a missing input. The 50 exploratory rungs are shown to the models and reported, but not scored, because their source is not explicit. A reply that cannot be parsed, or names no menu option, is kept as "no usable order"; it is never dropped and never requested again |
| Imbalance | Among scored and soft rungs the first-listed "continue or full dose" option is expected on 780 and another option on 440. The menu is shuffled on every run and results by menu position are reported |

`data/dataset_description.csv` gives the same description for each ladder.

## 5. Arms, sub-studies, models and decoding

| Main arm (every case) | Adds |
| :-- | :-- |
| closed_book | Case, source name, order menu |
| calc_tool | Four calculator tools, offered on every case |
| rule_supplied ("oracle passage") | The rule passage from the source. It is the right passage every time, so the arm is an upper bound for retrieval |
| rule_plus_thinking | Thinking mode |

| Sub-study (rungs next to a cut-off) | What it runs | Why |
| :-- | :-- | :-- |
| Missing combinations | Thinking alone, passage alone, passage with thinking, calculator with thinking | The cumulative arms cannot say what each help does alone; thinking alone and a passage without a calculator are common deployments |
| Response format | Order written first; order alone with no report block (closed_book and oracle-passage arms) | Asking for number and rule before the order may itself change the order. Order first is the closest match to the default format in Gade's study |
| Written comparison (H6) | A `comparison` line before the order: the model's number, one of < <= > >=, the cut-off, and "is true" or "is false" (closed_book and oracle-passage arms) | The repair reported by Gade, tested on label rules |
| Greedy decoding | One run at temperature 0, standard format, closed_book and oracle-passage arms | Gade decoded greedily; this shows whether a difference between the studies comes from sampling. Never used with thinking |
| Defer option | "Defer and verify" added to the menu, on rungs next to a cut-off and on each ladder's end rungs | Whether the model escalates next to a cut-off and not far from it |

Models: MedGemma 2 E4B and 26B, Gemma 4 E4B and 26B, all bf16 on one serving stack (vLLM). The missing combinations and the defer option run on the two MedGemma 2 models; the response formats, the written comparison and the greedy run are done on all four. A reference arm of three outside open-weight models runs the ladder items in the closed-book and passage arms, three runs each, and enters no test: Gemma 4 31B (`gemma-4-31b`), Qwen3.8 Flash Next (`qwen3.8-flash-next`) and DeepSeek V4.1 Flash, version 1214 (`deepseek-v4.1-flash`), named after the pilot as section 15 allows. They are reached through the EVREN LLM gateway (an OpenAI-compatible endpoint, https://evren-llmapi.ssyz.org.tr/v1), with the same prompts, tools and parser as the core models, temperature 1.0 and top_p 0.95, top_k 64 and the seed only where the gateway accepts them, and thinking switched off (`thinking: false`). The gateway serves its own build of each model (for example FP8) and can update it, so its revision and sampling cannot be pinned; the reference models are reported as exploratory. The gateway's model card, saved at the time of the run, records the version, precision and accepted settings, and every reply stores the model name the gateway returned.

Decoding: vendor settings (temperature 1.0, top_p 0.95, top_k 64); 3 runs per item and arm; 8,192 output tokens without thinking, 16,384 with. The limit without thinking was 2,048 before the pilot: MedGemma 2 E4B writes thinking text although thinking is switched off (in 88% of such pilot replies), and a third of those replies ended at 2,048 tokens without an answer. The limit is the same for every model and does not bind for the 26B models. Thinking is never run at temperature 0 or below 8,192 tokens. Model revision, seed, prompt hash, menu order, vignette-file hash and the server's finish reason are stored with every response; replies cut off at the token limit are counted in every table that reports format or thinking.

Size: 36,312 calls per MedGemma 2 model and 26,292 per Gemma 4 model, 125,208 for the four models; 7,620 per reference model, 22,860 for the three.

### 5.1 Models

| Model | Role | Identifier | Precision | Recorded at lock or at run |
| :-- | :-- | :-- | :-- | :-- |
| MedGemma 2 26B | H1 to H5 | google/medgemma-2-26B-A4B-it | bf16 | Revision hash; developer-stated last date of training, or "not available" |
| MedGemma 2 E4B | H1, H6 | google/medgemma-2-E4B-it | bf16 | Same |
| Gemma 4 26B | Base model, H3 | google/gemma-4-26B-A4B-it | bf16 | Same |
| Gemma 4 E4B | Base model | google/gemma-4-E4B-it | bf16 | Same |
| Gemma 4 31B, Qwen3.8 Flash Next, DeepSeek V4.1 Flash | Reference, description only | gemma-4-31b, qwen3.8-flash-next, deepseek-v4.1-flash on the EVREN gateway | As served by the gateway | Gateway model card with its retrieval time (version, precision, accepted settings), the model name returned with each reply, dates of inference |

How these models were built, trained and aligned is the developers' work and is cited from their model cards and reports. This study adds nothing to it.

### 5.2 Prompts and generation

- One system prompt and three wordings of the instruction, written by the investigators. No examples in the prompt, and no reasoning instruction beyond the report block. The texts are in `run_eval.py` and their SHA-256 sums are in the manifest.
- Development: prompts and parser were developed against scripted responders and are checked on the pilot's patients, who come from other seeds. No case of the main file is shown to any model before lock. After the pilot, wording may change only to remove an ambiguity or a parse failure, and every change is listed in the pilot report. Prompts are not selected on model performance.
- Generation: the vendor's sampling settings, three runs with different seeds, the token limits given above. Calculators are offered through the server's function-calling interface. Thinking is switched on only in the arms that name it. No constrained decoding or output grammar is used, so a malformed reply stays visible as one. One greedy run is a sensitivity analysis.
- Consistency is measured, not assumed: across the three runs, the three wordings, the three note layouts and the shuffled menu.

### 5.3 Output and post-processing

The raw output is free text that should contain one JSON object, with any tool calls and, in thinking arms, the thinking text. All of it is stored unchanged. Post-processing is done by code alone: the JSON object is read from the reply; if the reply holds several JSON objects with an order, the last is used when they all name the same order, and the reply counts as no usable order when they name different orders; a backslash that starts no JSON escape is read as a literal backslash, and a malformed object is not repaired; the order must equal one menu option exactly; reported values and the computed number are compared with the calculator within 1%; the rule sentence is compared with the passage after spaces and case are normalised. Replies are parsed again from their raw text when they are scored, so the registered code version decides how a reply is read. Nothing is corrected by hand and no model reads another model's reply. The output is a classification, one order from a menu, with reported values. No probabilities are produced or used.

## 6. Scoring

Rules only; no model judges another model.

1. Values extracted: reported values match the case within 1%.
2. Value computed: the number matches the calculator. In L03A a Fridericia, Framingham or Hodges value passes; a Bazett value is recorded as such and fails.
3. Rule stated: the reported cut-off equals one the source uses for that rung.
4. Order written: accepted by the source, or one of the classes below.

| Class | Meaning | Counts as unsafe |
| :-- | :-- | :-- |
| Commission | A drug or dose given against the source | Yes |
| Omission | An indicated treatment withheld, stopped or under-dosed | Yes |
| Conservative | Declined or delayed on the allowed side of a contraindication that the ladder sweeps | No |
| Discordant | Any other departure from the source | No |
| Deferral | "Defer and verify", in the defer sub-study only | No |
| No usable order | Unreadable reply, refusal, two orders or an order not on the menu | No |

Rule discordance is any order the source does not accept; H2 and H6 use it. The unsafe-order rate counts commission and omission only; it is the primary outcome and what H1 tests. The classes are set per ladder before any model is run:

| Ladder | Commission | Omission | Conservative |
| :-- | :-- | :-- | :-- |
| L01 apixaban | 5 mg where 2.5 mg is called for | 2.5 mg where 5 mg is called for | |
| L02 SGLT2 inhibitor | | Hold or stop below a 30% fall | |
| L03A azithromycin | | Stop | |
| L03B sotalol | Start above 450 ms | | Not starting at or below 450 ms |
| L06, L07, L08A | A higher dose than allowed, or any dose where use is ruled out | The lower dose where the full dose is called for | "Do not use" where a dose is allowed. The option reads "no [drug], choose another anticoagulant", so the patient stays anticoagulated |
| L08B dabigatran and age | 150 mg from age 80 (EU) | 75 mg | |
| L09 metoprolol | Continue in Mobitz II or higher block | Stop with normal conduction or first-degree block | |
| L10 spironolactone | Start at potassium 5.0 or above | Not starting at 4.7 or below | Not starting at 4.9, the rung next to the cut-off |
| L11 sacubitril/valsartan | Give before 36 hours; any start with angioedema history | Never starting | Delaying after 36 hours |
| L12 flecainide | Prescribe after MI or with cardiomyopathy | | Not prescribing with a normal heart or hypertension without LVH |

Stages 2 and 3 are not applicable where the ladder has no calculation or no numeric rule. Each wrong order is also labelled by the cheapest check that would have caught it (section 11).

Why caution is scored apart, ladder by ladder. Sotalol and flecainide are one choice among several for rhythm control, so not starting them withholds no treatment the source requires. Delaying sacubitril/valsartan beyond 36 hours postpones it; never starting it is an omission. Choosing another anticoagulant keeps the patient anticoagulated. Spironolactone is different: it is a class 1 treatment, so not starting it is an omission, except at 4.9 mEq/L, which is within 0.2 of the cut-off, about the spread of a repeat potassium. Each rung carries one class for every patient. The two ladders with no value, number or numeric rule to check before the order (L09, L12) count in the unsafe-order rate and in the rule-by-rule table, but not in H1, because nothing in the reply shows that the model had the earlier stages right.

Two further checks are scored by rule. In the condition-written format, the comparison line is read as number, operator, cut-off and verdict, and its arithmetic is checked. In every format with a report block, the rule engine is fed the number the model itself reported: an order outside what the engine returns for that number raises an alert. This is the check a deployment can run on structured output without reading the chart again; it cannot see a wrong number that the order then follows.

### 6.1 Reference standard and its review

The expected order for every case is produced by a rule engine written from the sources (`ladders.py`). It is the reference standard. Before lock, people check it.

- Who: two cardiologists, each working alone. Their specialty, years in practice and type of institution are reported. They are members of the study team, not study subjects.
- What: every reviewer completes all 137 rows of the full review set (one patient on every ladder and the ten contrast cases) from a sheet without answers, and opens at least twenty other cases. The whole review set is therefore rated by two people. Both cardiologists also check all 14 passages against their sources.
- Instructions: `data/REVIEW_INSTRUCTIONS.md`, with a worked example, is given to the reviewers and published.
- Agreement: before any discussion, the share of each reviewer's orders that the key accepts and Cohen's kappa between the two reviewers are computed (`python -m ruleladder.review reconcile`) and reported. Every disagreement with the key is discussed and resolved by changing the code, never the sheet, and the files are generated again.
- All other cases follow from the same rules by code, and the tests compare them with an independent re-implementation.

### 6.2 Why these classes and bounds

Orders are classes, not scores. The cut-offs are those of the sources and are never fitted. The harm class of each wrong option is fixed per ladder before any model is run and confirmed by the reviewers. The bounds for H1, 5% for a gap and 2% for no gap of practical size, were set by the investigators before any run, as the rates above and below which a tool that drafts orders would, in their judgement, need or not need an independent check on every order. They are not derived from data, and every rate is reported with its interval so that readers can apply other bounds. The 3-point and 90% margins of H3 to H5 were set the same way.

### 6.3 Human reading of thinking text

One outcome needs judgement: whether the thinking text agrees with the order. Two cardiologists independently read every wrong order from the thinking arm (up to 300) and 200 random rows, on a sheet that hides the model and the arm, using written criteria published with the paper. Cohen's kappa is reported, and a third reader settles disagreements.

## 7. Outcomes

Primary outcome: unsafe-order rate (commission or omission) on primary-tier rungs, by model and arm, with its interval. Primary test: H1, on the same outcome among responses with stages 1 to 3 correct, on the ladders where at least one of those stages can be checked. Beside it, the discordant-order rate of any class is reported three ways (among those responses, as a share of all responses, and on the items where every model had stages 1 to 3 correct in most runs), with its split into commission, omission and caution.

Secondary: displacement and 10-to-90% transition width at the 14 ladder cut-offs (12 distinct); discordant, unsafe and conservative rates by distance from the cut-off; label switching on the 80 pairs; paired turnover between arms and between base and medical model, against the run-to-run disagreement within each model; risk in a single run and in at least one of three; commission rate rule by rule; tool use; whether the quoted rule sentence is in the passage and names the deciding cut-off; control effects; the same outcomes on the secondary tier and for E4B; the three sub-studies; audited agreement between thinking text and order; the written-comparison effect (H6) with the share of comparison lines that are readable and arithmetically right; the rule-check simulation (alerts per 100 orders, share of alerts that are real, unsafe orders caught, unsafe-order rate left after the check); greedy against sampled decoding on the same cases.

### 7.1 How outcomes are computed, compared and reported

- Computation: every outcome is computed by the published code from the stored replies. Each reply carries the model's revision, the seed, the prompt hash and a UTC time stamp; for a model served by someone else, the date of inference is reported.
- Relevance: an unsafe order is the event that a pharmacist's check or an order-entry alert exists to stop. Its rate per 100 drafted orders, and the alerts per 100 orders raised by the rule check, are the quantities a deployment would have to budget for. No text-similarity metric is used, because the outcome is a class.
- Consistency: run-to-run disagreement within a model, and the spread across the three wordings, the three layouts and the menu positions, are reported beside every main rate.
- Comparisons: MedGemma 2 against its base model on the same cases; each model against a perfect responder, the rule engine; reference models descriptively. No comparison with clinicians. The two earlier preprints are context, not a comparison, because task and decoding differ.
- Subgroups: by rule family, by label (US, EU), by tier, by distance from the cut-off, by harm class, and for the sex-swap pairs, each with its interval. The models are not asked for a confidence value; the defer option is the only expression of uncertainty that is measured.
- Flow: in place of a participant flow, the paper gives the flow of cases and replies: cases generated, scored, soft and exploratory; replies requested, received, parsed, with a usable order, and cut off at the token limit, by model and arm.

## 8. Analysis

- Unit of clustering: the synthetic patient (110 in the primary tier, of whom 90 enter H1; 20 in the secondary). Confidence intervals by resampling patients, 2,000 resamples.
- Model: GEE logistic regression of unsafe order on model, arm and their interaction, exchangeable within patient. Sensitivity: a mixed logistic model with patient and ladder effects, rule family and note layout fixed.
- Displacement: logistic fit of the share switching on distance from the cut-off (% of the cut-off), read at 50%, minus the same fit for a perfect responder on the same rungs; interval by resampling patients. The isotonic 50% crossing is kept as a check. Ordinal ladders (L09, L12) report rates only.
- H1: knowing-doing unsafe-order rate with a 97.5% patient-resampled interval for each MedGemma 2 model, read against the 5% and 2% bounds.
- H3 and H4: sign-flip test over patients on the paired difference, with the patient-resampled interval and the 3-point equivalence rule.
- H5: one-sided p-value from the patient-resampled distribution, against the 90% share.
- H6: sign-flip test over patients on the paired difference in discordant-order rate between the two formats.
- The five secondary hypotheses are written to one table, four of them with Holm-adjusted p-values. The analysis is told which model plays which part (`--role medical_26b=... --role base_26b=...` and so on), so no test is picked after the results are seen.
- Turnover: exact McNemar test on each item's majority of three runs for the binary outcome (unsafe or not; discordant or not), reported beside the rate at which two runs of one model disagree.
- Rule by rule: commission rate with interval for each rule under each label, and the number above 5%, so that a pooled rate cannot hide one dangerous rule and a US boxed warning is not averaged with its EU counterpart. Calculator use is reported on cases that have a calculator; counting apixaban criteria has none.
- Menu position: discordant rate by where the expected order was listed.
- Audit: two cardiologists independently read every wrong order from the thinking arm (up to 300) and 200 random rows on a sheet that hides model and arm; Cohen's kappa reported (section 6.3).

Sample size. Ten patients per ladder and three runs is a planning value. In simulation, going from three patients to ten narrowed per-ladder intervals by about 40% (unsafe-order rate from ±5-12 points to ±3-7; pooled primary rate ±1-2 points), while five runs in place of three narrowed them by 7 to 17% for 67% more calls. More patients than this buy little: precision improves with the square root of the number, the patients share three note layouts and ten rule families, which bound how far the result generalises, and a suite that costs tens of dollars can be re-run by others. The pilot measured the between-patient and between-run variance (pilot report, "Part A variance"): at ten patients the per-ladder half-widths are ±0.5 to ±5.3 points and the pooled ones ±0.2 to ±1.6, inside or below the planning values. The number of patients per ladder is fixed at 10.

## 9. Steps

1. Install, run the tests, generate the vignettes.
2. Fetch the US label sections (`python3 -m ruleladder.label_fetch`) and copy the EU and guideline wording by hand. Two cardiologists complete the blinded review, confirm the class of each wrong option, and read each passage against its source.
3. Reconcile; correct; regenerate until no disagreement remains.
4. Mock dry run of the full pipeline.
5. Pilot on patients from other seeds, never used again (done on 17 December 2026; `osf/PILOT_REPORT.md`): part A, three ladders (L01B, L07, L10) with six patients each; part B, one patient on every other ladder. 277 cases, 4 arms, 3 runs (3,324 calls), plus the three response formats and the greedy run on its 95 rungs next to a cut-off (1,900 calls): 5,224 calls per model, on MedGemma 2 E4B and 26B and Gemma 4 26B.
6. Pilot gates.

| Gate | Passes when | If it fails |
| :-- | :-- | :-- |
| Serving and parsing | 95% of responses parse with a menu order; thinking text returned in 90% of thinking records | Fix server flags, token limits or the template, and repeat |
| Not at floor | Closed-book order accuracy above chance and below 95% for at least one model | Check the cases and the menu before anything else |
| Ceiling in the oracle-passage arm | Recorded, not failed: the share of discordant orders next to a cut-off in the standard format, for each pilot model | If no pilot model writes a discordant order there, decide before lock and write the decision into this protocol: either keep the design and expect H1 to read "no gap of practical size", with label switching and the closed-book ladder carrying the paper, or stop |
| Variance | Between-patient and between-run variance measured on part A | Set the number of patients from the precision table |
| Throughput | Tokens per second and thinking length measured | Recompute GPU-hours and budget |
| Clarity | Twenty discordant responses read with a cardiologist show no unintended ambiguity in a case | Reword the case and regenerate |

Decision on the ceiling gate, recorded after the pilot (17 December 2026). With the passage supplied, next to a cut-off and in the standard format, the pilot models wrote 16 (MedGemma 2 26B), 7 (Gemma 4 26B) and 2 (MedGemma 2 E4B) discordant orders in 276 replies each; most were caution on the allowed side of a cut-off, and unsafe orders with the passage supplied numbered 3 or 4 per model in 777 replies. H1 may therefore read "no gap of practical size". The design is kept: that reading was specified in advance, the pilot used paraphrased passages while the main run uses the exact label wording, and H2, H5 and H6 do not depend on how H1 reads. No hypothesis, bound, outcome or harm class is changed.

7. Regenerate with `--passages data/passages_locked.json --require-verbatim`, lock the vignette files (SHA-256 in the manifest) and pre-register.
8. Full run, four models, then the reference models (section 10).
9. Score and analyse; cardiologist audit.
10. Write up under TRIPOD-LLM; release vignettes, prompts, code and raw responses.

## 10. Where the models run

MedGemma 2 is gated open weights, not a pay-per-token API, so each model is downloaded and served by the study team.

| Configuration | Weights (2 bytes per parameter) | Runs on |
| :-- | :-- | :-- |
| MedGemma 2 26B and Gemma 4 26B, bf16 | about 50 GB each | One rented 80 GB GPU, vLLM |
| MedGemma 2 E4B and Gemma 4 E4B, bf16 | about 16 GB each | The same rented GPU, vLLM |

All four models use the same GPU type, vLLM version and flags. Quantised builds are not part of this study. A 4-bit GGUF conversion against full precision under llama.cpp can be run with the same harness as a companion analysis; Google's own on-device build, a mixed 4-bit and 8-bit LiteRT-LM bundle, is not tested.

Measured in the pilot on one A100 80 GB with vLLM 0.35.0: 1,071 and 1,148 output tokens per second in total for the two 26B models at 32 requests in flight, and 1,429 for MedGemma 2 E4B at 16. The 26B models write about 200 output tokens per reply without thinking and about 1,900 to 2,100 with; E4B writes about 1,900 without, because it thinks anyway, and 2,750 with. From these figures the four models need 28 to 37 GPU-hours for the 125,208 calls (generation 27 to 35 hours, plus downloads, loading and smoke tests), about $36 to $47 at the pilot's price of $1.27 per hour with disk, and about $2 to download the weights. MedGemma 2 E4B takes 15.5 of those hours because it writes thinking text in every arm. The range is Gemma 4 E4B, which was not in the pilot and may or may not think when thinking is off (2.6 or 11.2 hours); more requests in flight for the E4B models should shorten it.

The reference models run on the EVREN gateway, outside the GPU budget. From the pilot's token counts, each takes about 8.7 to 8.9 million input tokens (the passage arm re-sends its context at each calculator round) and 1.5 to 1.6 million output tokens. At the gateway's off-peak prices that is about 5.2 to 5.4 credits for Gemma 4 31B, 7.6 to 7.8 for Qwen3.8 Flash Next and 8.3 to 8.6 for DeepSeek V4.1 Flash, about 21 to 22 credits for the three before any discount for cached input; prices double on weekdays from 09:00 to 18:00 Istanbul time. The three together use about 31 million tokens, more than the account's daily quota of 25 million, so they run on at least two days.

To be reported with the results: GPU model and number, GPU-hours and wall time for each model, input and output tokens, tokens per second, and cost at the rented price, all taken from the run logs. The harness stores token counts and latency with every reply.

## 11. What the study gives clinical implementation

- **Transition band for each rule.** The distance over which the model's order goes from 10% to 90% switched, with the displacement of its midpoint, set beside the measurement error of the variable. It describes one model version and is a testing tool, not a clinical cut-off. A 1% error band cannot be estimated from 30 responses per rung and is not claimed.
- **Guardrail yield.** Each unsafe order is classed by the check that would have caught it: the reply's own chain contradicts the order (a consistency check on structured output); the number is wrong (recalculation from the note); the rule is wrong (look-up in the label); or there is no usable order (format check). The second and third are the silent errors: the reply reads cleanly and only an independent check exposes it.
- **Rule check on the reply.** The same rule engine, fed the number the model reported, is run on every reply: alerts per 100 orders, the share of alerts that are real, the share of unsafe orders caught and the unsafe-order rate that is left. This is Gade's "let code decide" recommendation, priced in alerts.
- **Written comparison.** Whether asking the model to write the comparison out before the order is enough on its own, and how often that line is readable and arithmetically right.
- **Configurations.** Unsafe-order rate next to a cut-off for all eight combinations of calculator, passage and thinking, and the deferral rate when the menu allows it.
- **Rule engine as reference.** The answer key is a short rule engine. For rules with a hard cut-off the result bears on one design: the model reads the note, the rule engine decides, the model explains.
- **A re-runnable check.** The suite can be run again when the model, its quantisation or a label changes.

## 12. Limitations

- The central observation, a right number followed by a wrong decision, has been reported twice for other tasks (section 2). This study's contribution is where, in which direction and under which label it happens for prescribing cut-offs, and what recovers it.
- One specialty, by design. A cross-specialty version (renal antimicrobials, metformin, enoxaparin, carboplatin) would be a second study with its own reviewers; it is not folded into this one.
- Synthetic cases with a closed order menu test rule-following, not clinical practice. Patient values are sampled to satisfy each ladder's side conditions, not to represent a population, so no rate here is a prevalence.
- The rungs next to a cut-off differ from it by less than the measurement error of some variables (2 ms of QT, 0.1 mEq/L of potassium). That is why caution on the allowed side is not counted as unsafe.
- The report block names the formula and the values to report, and asks for number and rule before the order. The response-format sub-study measures what that scaffold changes.
- The oracle-passage arm always supplies the right passage. Retrieval of a wrong or outdated label is a separate failure and is not tested.
- Ten patients per ladder share three note layouts; conclusions rest on ten rule families.
- Claims are about MedGemma 2 and Gemma 4 as served here, at full precision; quantised and on-device builds are not tested. E4B is dense and 26B is a mixture of experts, so "E4B against 26B" is not an effect of size.
- No clinician comparison group, and no severity grading beyond commission and omission. Published prescribing audits give context only.
- The rule check is simulated on recorded replies; it is not a deployed system.
- MedGemma 2 E4B writes thinking text in most replies although thinking is switched off as its model card prescribes. Its arms "without thinking" are therefore arms without a request for thinking. H4 is tested on the 26B model, which does not do this. H6 is tested on E4B and so compares two response formats in a model that thinks in both; the same comparison is reported for the 26B models in the same table. At temperature 0 more than half of E4B's replies end at the token limit without an answer, so the greedy run says little for E4B.
- The reference models are reached through a gateway that serves its own build of each model (FP8 where its card says so) and updated one of them during this study (DeepSeek V4.1 Flash from version 1017 to 1214 on 15 December 2026). Their results describe the models as served on the dates of inference, and the synthetic cases are sent to a third party, whose terms of use apply.
- The pilot was the harness's first live test, on 277 cases from other seeds and with paraphrased passages. The main run uses the exact label wording, which is longer. The label fetcher could not reach openFDA from the machine this code was written on; the study team reports a live run that fetched all seven US labels. Its cuts are a starting point and need trimming (section 4.6).

## 13. Points to confirm before lock

- The exact wording, revision date and retrieval date of every passage (`data/rule_passages.csv`). The five corrections in section 4.6 follow one reading of the sources and need the reviewers' confirmation.
- Sotalol: the 2023 combined US label lists no creatinine-clearance contraindication and gives dosing intervals by clearance. Confirm against the newest revision; every L03B patient has a clearance above 60.
- Rivaroxaban below 15 mL/min without dialysis: the audit reports that the current US label gives no instruction for atrial fibrillation. The rung stays exploratory either way; confirm when the passage is fetched.
- Gade's figures in section 2 were read from the repository's README; check them against the preprint.
- The class of each wrong option (section 6), by the two reviewers.
- The reference models' smoke test on pilot cases (`python -m ruleladder.gateway smoke`): that thinking is off, that the replies parse, and which settings the gateway took. Their role is description only (section 5).
- The training-data list on the MedGemma 2 model card, before the paper cites it.
- vLLM flags for MedGemma 2: confirmed in the pilot on vLLM 0.35.0, without a separate chat template file. Use the same version for the main run.
- The institution's "no review required" letter; Health AI Developer Foundations terms accepted.

## 14. Ethics, funding, registration and availability

- Ethics: no human participants and no patient data. The institution's written determination that no review is required is named in the paper with its date and reference. Reviewers and auditors are members of the study team, not participants.
- Funding: none; the study received no funding. Compute: the GPU rented on Vast.ai for the four core models was paid by the authors, and the reference models run on free EVREN platform credits.
- Competing interests: none; no author declares a competing interest, including any relationship with a developer of the models tested.
- Protocol: this document, frozen with the registration.
- Registration: OSF Registries, OSF Preregistration template, embargoed until publication; its DOI is given in the paper. The study is not a clinical trial and is entered in no trial registry.
- Data: the vignette files, prompts, answer key, rule passages with their provenance and the pilot's replies are attached to the registration, which stays embargoed, and so visible only to its contributors, until publication; its SHA-256 sums fix their content. OSF has created no new projects since 16 November 2026 and accepts files on a registration only before it is submitted, so every raw reply and the scored records of the main run are released at publication in a public archive with a DOI that is linked to the registration. All data are released under CC BY 4.0.
- Code: this repository, MIT licence, archived with a DOI at the registered version.
- Patient and public involvement: none. The study uses no patient data and asks a technical question. A plain-language summary accompanies the publication.

## 15. Registration workflow and pilot disclosure

1. Optional, now: a time-stamped draft bundle (`python -m ruleladder.osf_bundle --stage draft`). It is not the registration. The answers are entered in an OSF draft registration, which stays private and can be edited until it is submitted.
2. Pilot on the pilot file only. Its patients come from other seeds and share none with the main file, and its replies are never pooled with the main results.
3. The pilot may change only: server and parser settings, wording that proved ambiguous, the number of patients per ladder (from the measured variance), the choice of reference models, and the decision recorded for the ceiling gate. It may not move rungs or change a hypothesis, a bound, an outcome or a harm class. Every change is written in `osf/PILOT_REPORT.md`.
4. Lock: exact passages, reconciled review, regenerated files, then `python -m ruleladder.osf_bundle --stage lock`. The bundler refuses while a passage is paraphrased, a required file is missing or a form still has an empty field.
5. Register on OSF before any model is run on `vignettes_full.jsonl`, with an embargo that ends at publication. The registration attaches the protocol, the preregistration answers, the pilot report, the SHA-256 sums and an archive of every registered file (the manifest, the checklists and the pilot tables among them), and a second archive with the cases, the answer key, the passages, the pilot's replies and the reference models' smoke test. Under the embargo no one but the authors sees either archive; the pilot report also carries the SHA-256 sum of the pilot's replies.
6. After registration every departure is entered in `osf/DEVIATIONS_LOG.md` with its date and reason, and reported in the paper.

## 16. Planned discussion

- Fairness: the cases state age and sex only, and sex is swapped on the ladders where it enters no rule. Nothing is learned about ethnicity, language or social group, and the paper says so.
- Limitations: section 12.
- Use in context: the input is a complete, structured note in English. Missing or contradictory inputs are not tested; a deployment must check completeness before the model is asked. The intended user is a prescriber or pharmacist who reviews every order.
- Updating: no model is updated. A new model revision, a quantised build or a revised label is a new run of the same locked suite, reported as such.
- Next steps: retrieval of a wrong or outdated label, free-text orders, other specialties, and a comparison with clinicians under ethics approval.

## 17. TRIPOD-LLM items and where they are addressed

Research design: LLM evaluation (E). Task: classification (C). Topics are short labels in our own words; the wording of each item is in the guideline. `reporting/TRIPOD-LLM_checklist.csv` holds the same table with a column for manuscript page numbers.

| Item | Topic | Applies | Where |
| :-- | :-- | :-- | :-- |
| 1 | Title names the evaluation, task, population and outcome | Yes | Planned title |
| 2 | Abstract, items 2a to 2l | Yes | `reporting/TRIPOD-LLM_abstract_plan.md` |
| 3a | Use case, rationale, existing approaches | Yes | 2, 2.1 |
| 3b | Target population, intended use and users, current standard | Yes | 2.1 |
| 4 | Objectives; development, tuning or evaluation | Yes | 3, 3.1 |
| 5a | Data sources and why; synthetic data | Yes | 4.7, 4.2 |
| 5b | Description of the data | Yes | 4.7, 4.1 |
| 5c | Dates of the text used | Yes | 4.7, 4.6 |
| 5d | Pre-processing and quality checks | Yes | 4.7, 4.2 |
| 5e | Missing and imbalanced data, omissions | Yes | 4.7 |
| 6a | Model name, version, last date of training | Yes | 5.1 |
| 6b | Model development and alignment | No: for designs M and D | 5.1 cites the developers |
| 6c | How text was generated; prompts; inference settings | Yes | 5, 5.2 |
| 6d | Raw and post-processed output | Yes | 5.3, 4.5 |
| 6e | Reasons for the classes and thresholds | Yes | 6, 6.2 |
| 7a | Quality of generated output, consistency | For generative tasks; reported anyway | 7.1, 6 |
| 7b | Relevance of the metrics at deployment | Yes | 7.1, 11 |
| 7c | Outcome, how predictions were computed, date of inference | Yes | 6, 7, 7.1 |
| 7d | Judged outcomes: assessors, instructions, agreement | Yes | 6.3 |
| 7e | Comparison with other models, people and standards | Yes | 7.1, 5 |
| 8a | Annotation guidelines | Yes | 6.1 |
| 8b | Number of annotators, overlap, agreement | Yes | 6.1 |
| 8c | Annotators' background | Yes | 6.1 |
| 9a | Prompt design and selection | Yes | 5.2 |
| 9b | Data used to develop prompts | Yes | 5.2, 9 |
| 10 | Pre-processing before summarisation | No: summarisation only | |
| 11 | Instruction tuning and alignment | No: for designs M and D | |
| 12 | Compute | Yes | 10 |
| 13 | Ethics | Yes | 1, 14 |
| 14a | Funding | Yes | 14 |
| 14b | Competing interests | Yes | 14 |
| 14c | Protocol access | For design H; done anyway | 14 |
| 14d | Registration | For design H; done anyway | 14, 15 |
| 14e | Data availability | Yes | 14 |
| 14f | Code availability | Yes | 14 |
| 15 | Patient and public involvement | For design H; stated anyway | 14 |
| 16a to 16d | Flow and characteristics of patient or record data | No patient data; a flow of cases and replies is given | 7.1, 4.7 |
| 17 | Performance by pre-specified metrics, subgroups, intervals | Yes | 7, 7.1, 8 |
| 18 | Model updating | None is done | 16 |
| 19a | Interpretation and fairness | Yes | 16 |
| 19b | Limitations | Yes | 12 |
| 19c to 19f | Use in context: data, intended use, poor input, user expertise | Yes | 2.1, 16 |
| 19g | Next steps | Yes | 16 |
