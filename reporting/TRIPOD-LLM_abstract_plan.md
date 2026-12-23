# Planned abstract, by the TRIPOD-LLM for Abstracts checklist

*Planning version, completed before the study. The checklist of the finished paper is `paper/tables/TableS2.csv`.*

Items 2a to 2l of the guideline (Gallifant et al., Nat Med 2025). Topics are in our own words. Text in
[brackets] is filled in after the run; nothing in brackets is a result. Items 2g and 2l are not required for an
evaluation of existing models outside a healthcare setting; 2l is completed anyway.

| Item | Topic | Planned sentence |
| :-- | :-- | :-- |
| 2a | Title | Evaluation of the MedGemma 2 large language models for cardiovascular prescribing orders at drug-label cut-offs in synthetic adult patients: unsafe orders despite a correct value, calculation and rule (the Rule Ladders study) |
| 2b | Background: context, use case, reason | Language models are used to draft or check medication orders. Earlier work shows that a model can state the right number and still decide wrongly; whether this holds at drug-label cut-offs, where and in which direction, is unknown |
| 2c | Objectives | To evaluate, without developing or tuning any model, how often MedGemma 2 writes an unsafe order although its reply shows the right values, calculation and rule, and to locate its effective cut-off against the label's |
| 2d | Methods: setting | Pre-registered evaluation on synthetic cases; no patient data and no clinical setting. Four models served locally in bf16 at the vendor's sampling settings, three reference models through an API gateway; three runs per case |
| 2e | Methods: data | 1,441 synthetic cases generated from fixed seeds: 1,270 ladder cases (130 patients moved in 7 or 8 steps across cut-offs of ten rule families from US and EU labels and guidelines) and 171 controls. No training or tuning data; a separate-seed pilot of 277 cases |
| 2f | Methods: models and versions | MedGemma 2 26B and E4B and their base models Gemma 4 26B and E4B [revision hashes; dates of inference], with three reference models, Gemma 4 31B, Qwen3.8 Flash Next and DeepSeek V4.1 Flash [gateway versions; dates of inference] |
| 2g | Methods: model building | Not applicable: no model was built or tuned |
| 2h | Methods: task, inputs, outputs | Input: a short clinical note, the named source and an order menu, with a calculator, the label text and thinking added in turn. Output: reported values, one computed number, the rule and one order from the menu |
| 2i | Methods: evaluation data, endpoint, measures | Orders scored by rule against the source and checked by two cardiologists. Primary endpoint: unsafe orders (commission or omission) among replies with values, number and rule correct, with the label supplied; a gap if the lower 97.5% bound exceeds 5%, none of practical size if the upper bound is below 2%. All cases were generated after the models' release |
| 2j | Results | Unsafe-order rate with the earlier stages correct: [x% (interval)] for 26B and [x% (interval)] for E4B; reading: [gap / no gap of practical size / inconclusive]. Displacement at [k] of 12 cut-offs. Both labels followed in [x%] of 80 pairs. Written comparison: [x% to x%]. Rule check: [x] alerts per 100 orders, [x%] of unsafe orders caught |
| 2k | Discussion: implications, concerns | [One sentence on whether the label in the prompt is enough, and what check is needed.] Synthetic cases with a closed menu test rule-following, not practice |
| 2l | Registration | OSF Registries [DOI], registered before any model was run on the evaluation cases |

Word budget: most journals allow 250 to 300 words; each row is one sentence of the abstract.
