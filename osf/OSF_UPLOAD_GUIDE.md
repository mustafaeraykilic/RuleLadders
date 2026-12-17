# What to upload to OSF, and when

The registration is made once: after the pilot, and before any model is run on `vignettes_full.jsonl`.
Since 16 November 2026 OSF creates no new projects or components, and from 19 February 2027 existing projects are
read-only. Registrations are not affected: they are started directly, without a project, and carry their own files.
OSF's screens change; where a button is named differently, follow OSF's own help pages.

## A. Now: the draft registration

The draft exists: https://osf.io/registries/drafts/6b245256de6894a77ec5d4dc (template "OSF Preregistration",
2026 version; created 18 December 2026). It is private and can be edited until it is submitted. Every text field
holds the answers of `OSF_PREREGISTRATION.md`; two fields say TO FILL (ethics reference, code version).
A time-stamped draft bundle can still be made for your own records; it is not a registration:

    python -m ruleladder.osf_bundle --stage draft --out osf_bundle_draft

## B. Between draft and registration

1. Trim the seven US passages, copy the three EU and four guideline texts, and check them:
   `python -m ruleladder.label_fetch --check data/passages_locked.json --out data/label_sections`
2. The two cardiologists complete `review_blinded.csv` (instructions: `data/REVIEW_INSTRUCTIONS.md`). They do not
   receive `answer_key.csv`. Reconcile: `python -m ruleladder.review reconcile --key data/answer_key.csv --sheets r1.csv r2.csv --out data/review_report.csv`
3. Run the pilot on `vignettes_pilot.jsonl` only (done on 17 December 2026). Complete the clarity gate and the sign-off in `osf/PILOT_REPORT.md` (done).
4. Run the reference models' smoke test on pilot cases (`docs/EVREN_RUNBOOK.md`, steps 1 to 4; done on 17 December 2026). Keep its files in `results/reference/`: the bundler puts them in the private archive.
5. Complete every empty field in `osf/OSF_PREREGISTRATION.md` and the protocol's section 14 (ethics reference, code version), and the same two fields on the OSF draft ("Other" page). `--stage lock` searches every registered text file for TO FILL.
6. Regenerate: `python -m ruleladder.generate_vignettes --passages data/passages_locked.json --require-verbatim`
7. Make the Git commit, and give its hash in the preregistration answers ("Code version").
8. Add the co-authors as contributors on the draft's Metadata page (OSF emails each of them).

## C. Registration

    python -m ruleladder.osf_bundle --stage lock --out osf_bundle_lock

Run it where `pilot_results.tar.gz` and `results/reference/` are present (the copy on your computer), so that both go
into the private archive. The command refuses, and says why, while a passage is paraphrased, a required file is
missing, a data file no longer matches the manifest, or a registered text still has an empty field.

1. Open the draft. On the page "Research Design", question "Study design", attach the five files of
   `osf_bundle_lock/osf_upload/` that the command lists for it: `PROTOCOL.md`, `OSF_PREREGISTRATION.md`,
   `PILOT_REPORT.md`, `SHA256SUMS.txt` and `registration_files.zip`.
2. On the page "Sampling", question "Data collection procedures - File upload", attach `private_until_publication.zip`
   (cases, answer key, blinded sheet, locked passages, the pilot file as run, the clarity sheet, the pilot's replies and
   the reference models' smoke test). OSF accepts files only before submission: check both uploads on the Review page.
3. Paste any text that changed since the draft was filled (compare with `OSF_PREREGISTRATION.md`).
4. Register, and choose an embargo that ends at publication (OSF allows up to four years). Under the embargo the
   registration, its files included, is visible to no one but its contributors. The time stamp is fixed on submission.
5. Every author approves the registration when OSF asks. Note the registration DOI for the paper and for item 2l
   of the abstract. The registered files are frozen and are not edited afterwards.
6. For blinded peer review, create a view-only link with the option that hides contributor names, and give that
   link to the journal. The link also opens the private archive: give it to the journal only.
7. Only now run the models on `vignettes_full.jsonl`: the four core models on the rented GPU, the reference models on EVREN (`python -m ruleladder.gateway run --confirm-registered`).

## D. After the run

- Enter every departure in `DEVIATIONS_LOG.md` when it happens.
- At publication: end the embargo, which makes the registration and both archives public; deposit every raw reply
  and the scored records of the main run in a public archive with a DOI (OSF no longer takes new files) and link it
  to the registration; archive the code at the registered version with a DOI; put the registration DOI in the paper.

## What the registration fixes

`SHA256SUMS.txt` lists every registered file and every file of the private archive. Anyone who is later given the
cases and the key can check that they are the ones registered:

    sha256sum -c SHA256SUMS.txt

| File | Where on OSF | Why |
| :-- | :-- | :-- |
| `PROTOCOL.md`, `OSF_PREREGISTRATION.md`, `PILOT_REPORT.md`, `SHA256SUMS.txt` | Question "Study design" | The plan, the form's answers as a file, the pilot disclosure, the sums |
| `registration_files.zip` | Question "Study design" | All registered files: the above, the TRIPOD-LLM checklist and abstract plan, `MANIFEST.json`, `rule_passages.csv`, `ladder_summary.csv`, `dataset_description.csv`, `REVIEW_INSTRUCTIONS.md`, `review_report.csv`, the pilot tables `pilot_*.csv`, `DEVIATIONS_LOG.md` |
| `private_until_publication.zip` | Question "Data collection procedures" | `vignettes_full.jsonl`, `vignettes_pilot.jsonl`, `answer_key.csv`, `review_blinded.csv`, `passages_locked.json`, `vignettes_pilot_as_run.jsonl`, `clarity_gate_20_cases.csv`, `pilot_results.tar.gz`, `reference_smoke_test.zip`: kept from the models until publication |
