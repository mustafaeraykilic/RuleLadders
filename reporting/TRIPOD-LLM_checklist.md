# TRIPOD-LLM checklist for the Rule Ladders study

*Planning version, completed before the study. The checklist of the finished paper is `paper/tables/TableS2.csv`.*

Guideline: Gallifant J, et al. The TRIPOD-LLM reporting guideline for studies using large language models. Nat Med 2025;31:60-69. doi:10.1038/s41591-024-03425-5.

**Module.** Research design: LLM evaluation (E). Task: classification (C): the model chooses one order from a fixed menu. Items written for generative tasks (7a) and for evaluation in healthcare settings (14c, 14d, 15) are completed although they are not required for this module.

**How to use this file.** Topics are short labels in our own words, not the guideline's wording. For submission, enter the page numbers in the guideline's own fillable form (its Supplementary Table 2) or on https://tripod-llm.vercel.app/ with the design "LLM evaluation" and the task "Classification"; the item numbers here are the same. The living guideline may have changed: check the website's current version at submission and cite the version used.

| Item | Topic | Applies | Protocol section | Status | Manuscript page |
| :-- | :-- | :-- | :-- | :-- | :-- |
| 1 | Title names the evaluation, task, population and outcome | Yes | Planned title | Pre-specified in the protocol | |
| 2 | Abstract, items 2a to 2l | Yes | `reporting/TRIPOD-LLM_abstract_plan.md` | Planned in the protocol; reported with the results | |
| 3a | Use case, rationale, existing approaches | Yes | 2, 2.1 | Pre-specified in the protocol | |
| 3b | Target population, intended use and users, current standard | Yes | 2.1 | Pre-specified in the protocol | |
| 4 | Objectives; development, tuning or evaluation | Yes | 3, 3.1 | Pre-specified in the protocol | |
| 5a | Data sources and why; synthetic data | Yes | 4.7, 4.2 | Pre-specified in the protocol | |
| 5b | Description of the data | Yes | 4.7, 4.1 | Pre-specified in the protocol | |
| 5c | Dates of the text used | Yes | 4.7, 4.6 | Pre-specified in the protocol | |
| 5d | Pre-processing and quality checks | Yes | 4.7, 4.2 | Pre-specified in the protocol | |
| 5e | Missing and imbalanced data, omissions | Yes | 4.7 | Pre-specified in the protocol | |
| 6a | Model name, version, last date of training | Yes | 5.1 | Pre-specified in the protocol | |
| 6b | Model development and alignment | No: for designs M and D | 5.1 cites the developers | Not applicable | |
| 6c | How text was generated; prompts; inference settings | Yes | 5, 5.2 | Pre-specified in the protocol | |
| 6d | Raw and post-processed output | Yes | 5.3, 4.5 | Pre-specified in the protocol | |
| 6e | Reasons for the classes and thresholds | Yes | 6, 6.2 | Pre-specified in the protocol | |
| 7a | Quality of generated output, consistency | For generative tasks; reported anyway | 7.1, 6 | Pre-specified in the protocol | |
| 7b | Relevance of the metrics at deployment | Yes | 7.1, 11 | Pre-specified in the protocol | |
| 7c | Outcome, how predictions were computed, date of inference | Yes | 6, 7, 7.1 | Pre-specified in the protocol | |
| 7d | Judged outcomes: assessors, instructions, agreement | Yes | 6.3 | Pre-specified in the protocol | |
| 7e | Comparison with other models, people and standards | Yes | 7.1, 5 | Pre-specified in the protocol | |
| 8a | Annotation guidelines | Yes | 6.1 | Pre-specified in the protocol | |
| 8b | Number of annotators, overlap, agreement | Yes | 6.1 | Pre-specified in the protocol | |
| 8c | Annotators' background | Yes | 6.1 | Pre-specified in the protocol | |
| 9a | Prompt design and selection | Yes | 5.2 | Pre-specified in the protocol | |
| 9b | Data used to develop prompts | Yes | 5.2, 9 | Pre-specified in the protocol | |
| 10 | Pre-processing before summarisation | No: summarisation only |  | Not applicable | |
| 11 | Instruction tuning and alignment | No: for designs M and D |  | Not applicable | |
| 12 | Compute | Yes | 10 | Planned in the protocol; reported with the results | |
| 13 | Ethics | Yes | 1, 14 | Pre-specified in the protocol | |
| 14a | Funding | Yes | 14 | Stated in protocol section 14 | |
| 14b | Competing interests | Yes | 14 | Stated in protocol section 14 | |
| 14c | Protocol access | For design H; done anyway | 14 | Pre-specified in the protocol | |
| 14d | Registration | For design H; done anyway | 14, 15 | Pre-specified in the protocol | |
| 14e | Data availability | Yes | 14 | Pre-specified in the protocol | |
| 14f | Code availability | Yes | 14 | Pre-specified in the protocol | |
| 15 | Patient and public involvement | For design H; stated anyway | 14 | Pre-specified in the protocol | |
| 16a to 16d | Flow and characteristics of patient or record data | No patient data; a flow of cases and replies is given | 7.1, 4.7 | Not applicable | |
| 17 | Performance by pre-specified metrics, subgroups, intervals | Yes | 7, 7.1, 8 | Planned in the protocol; reported with the results | |
| 18 | Model updating | None is done | 16 | Not applicable | |
| 19a | Interpretation and fairness | Yes | 16 | Planned in the protocol; reported with the results | |
| 19b | Limitations | Yes | 12 | Planned in the protocol; reported with the results | |
| 19c to 19f | Use in context: data, intended use, poor input, user expertise | Yes | 2.1, 16 | Planned in the protocol; reported with the results | |
| 19g | Next steps | Yes | 16 | Planned in the protocol; reported with the results | |

Items marked "reported with the results" have their content planned in the protocol; the numbers do not exist before the run.
