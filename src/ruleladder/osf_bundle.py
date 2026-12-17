"""Freeze the files that go to OSF, with their SHA-256 sums.

    python -m ruleladder.osf_bundle --stage draft --out osf_bundle_draft
    python -m ruleladder.osf_bundle --stage lock --out osf_bundle_lock

`draft` (older name: `prepilot`) is a time-stamped copy of the design with its open points listed; it is not a
registration. `lock` is the registration proper, made after the pilot and before any model is run on the main vignette file. It is
refused unless every passage carries exact wording, the pilot report is filled in and the reviewers' sheets
have been reconciled.

Two folders are written. `registration/` holds the registered files. `private_until_publication/` holds the
cases, the answer key, the passages, the pilot's replies and the replies read at the clarity gate, which must not be
public before the runs, because a public copy could be read by, or trained into, the models under test. Since
16 November 2026 OSF creates no new projects, so both go into the registration itself, which is embargoed until
publication (an embargoed registration is not visible to anyone but its contributors). OSF takes at most five files
per question, so `osf_upload/` holds what is attached: the protocol, the preregistration answers, the pilot report,
`SHA256SUMS.txt` and `registration_files.zip` on the question "Study design", and `private_until_publication.zip` on
"Data collection procedures". `SHA256SUMS.txt` lists every file inside both archives.
The pilot report's tables (`osf/pilot_*.csv`) go into `registration/`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from ruleladder import __version__

REGISTRATION = (  # (path in the repository, required at lock)
    ("PROTOCOL.md", True), ("osf/OSF_PREREGISTRATION.md", True), ("reporting/TRIPOD-LLM_checklist.md", True),
    ("reporting/TRIPOD-LLM_checklist.csv", True), ("reporting/TRIPOD-LLM_abstract_plan.md", True),
    ("osf/PILOT_REPORT.md", True), ("osf/DEVIATIONS_LOG.md", True), ("data/MANIFEST.json", True),
    ("data/rule_passages.csv", True), ("data/ladder_summary.csv", True), ("data/dataset_description.csv", True),
    ("data/REVIEW_INSTRUCTIONS.md", True), ("data/review_report.csv", True), ("CHANGES.md", False), ("LICENSE", False),
)
PRIVATE = (
    ("data/vignettes_full.jsonl", True), ("data/vignettes_pilot.jsonl", True), ("data/answer_key.csv", True),
    ("data/review_blinded.csv", True), ("data/passages_locked.json", True),
)
PILOT_TABLES = "osf/pilot_*.csv"  # the numbers of the pilot report: rates and counts, no case text
PRIVATE_OPTIONAL = (  # quote pilot cases and passages
    "osf/clarity_gate_20_cases.csv",
    "data/vignettes_pilot_as_run.jsonl",  # the pilot file exactly as the pilot ran it, before the L11 rename
    "pilot_results.tar.gz",  # the pilot's raw replies; its SHA-256 sum is also in the pilot report
)
PRIVATE_FOLDERS = (("results/reference", "reference_smoke_test.zip"),)  # zipped whole when present
UPLOAD_SINGLE = ("PROTOCOL.md", "OSF_PREREGISTRATION.md", "PILOT_REPORT.md", "SHA256SUMS.txt")
ALSO_PASTED_INTO_OSF = ("osf/OSF_PROJECT_DESCRIPTION.md",)  # not frozen, but it says where every file goes on OSF
PLACEHOLDER = "TO FILL"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def problems_at_lock(root: Path) -> list[str]:
    """Everything that still stands between the repository and a registration."""
    found = []
    for rel, required in REGISTRATION + PRIVATE:
        if required and not (root / rel).exists():
            found.append(f"missing: {rel}")
    manifest_path = root / "data/MANIFEST.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        loose = sorted(k for k, v in manifest.get("passage_wording", {}).items() if v != "verbatim")
        if loose:
            found.append("passages still paraphrased: " + ", ".join(loose))
        if not manifest.get("passages_file"):
            found.append("the manifest was not generated with --passages data/passages_locked.json --require-verbatim")
        for name, digest in manifest.get("sha256", {}).items():
            if (root / "data" / name).exists() and sha256(root / "data" / name) != digest:
                found.append(f"data/{name} has changed since the manifest was written: regenerate")
    texts = [rel for rel, _ in REGISTRATION if rel.endswith((".md", ".csv"))] + list(ALSO_PASTED_INTO_OSF)
    for rel in texts:
        if (root / rel).exists():
            empty = sum(PLACEHOLDER in line for line in (root / rel).read_text(encoding="utf-8").splitlines()
                        if not line.startswith(">"))
            if empty:
                found.append(f"{rel}: {empty} line(s) still to fill")
    return found


def build(root: Path, out: Path, stage: str) -> dict:
    issues = problems_at_lock(root)
    if stage == "lock" and issues:
        raise SystemExit("Not ready to register:\n- " + "\n- ".join(issues))
    if out.exists():
        shutil.rmtree(out)
    sums, copied = [], {"registration": [], "private_until_publication": []}
    pilot_tables = tuple((p.relative_to(root).as_posix(), False) for p in sorted(root.glob(PILOT_TABLES)))
    private = PRIVATE + tuple((rel, False) for rel in PRIVATE_OPTIONAL)
    for folder, files in (("registration", REGISTRATION + pilot_tables), ("private_until_publication", private)):
        (out / folder).mkdir(parents=True)
        for rel, _ in files:
            src = root / rel
            if not src.exists():
                continue
            shutil.copy2(src, out / folder / src.name)
            sums.append(f"{sha256(src)}  {folder}/{src.name}")
            copied[folder].append(src.name)
    for rel, name in PRIVATE_FOLDERS:
        files = sorted(p for p in (root / rel).rglob("*") if p.is_file()) if (root / rel).is_dir() else []
        if files:
            target = out / "private_until_publication" / name
            _zip(target, files, root / rel)
            sums.append(f"{sha256(target)}  private_until_publication/{name}")
            copied["private_until_publication"].append(name)
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    header = [f"# Rule ladders, package {__version__}, stage: {stage}, written {stamp}",
              "# Every file of the private folder is listed here, so the registration fixes its content.",
              "# Check with: sha256sum -c SHA256SUMS.txt (from this folder)"]
    if stage != "lock":
        header += ["# DRAFT. Not a registration. Open points:"] + [f"#   {i}" for i in issues]
    (out / "SHA256SUMS.txt").write_text("\n".join(header + sorted(sums, key=lambda x: x.split("  ")[1])) + "\n", encoding="utf-8")
    shutil.copy2(out / "SHA256SUMS.txt", out / "registration" / "SHA256SUMS.txt")
    archive = out.with_suffix(".zip")
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(out.rglob("*")):
            if path.is_file():
                z.write(path, path.relative_to(out.parent))
    upload = out / "osf_upload"  # what is attached to the registration: at most five files per OSF question
    upload.mkdir()
    for name in UPLOAD_SINGLE:
        shutil.copy2(out / "registration" / name, upload / name)
    for folder in ("registration", "private_until_publication"):
        _zip(upload / f"{folder if folder != 'registration' else 'registration_files'}.zip",
             sorted(p for p in (out / folder).rglob("*") if p.is_file()), out / folder)
    attach = {"Study design": [*UPLOAD_SINGLE, "registration_files.zip"],
              "Data collection procedures": ["private_until_publication.zip"]}
    return {"stage": stage, "folder": str(out), "zip": str(archive), "files": copied, "open_points": issues,
            "upload": attach}


def _zip(target: Path, files: list[Path], base: Path) -> None:
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for path in files:
            z.write(path, path.relative_to(base))


def main() -> None:
    parser = argparse.ArgumentParser(description="Freeze the files that go to OSF, with their SHA-256 sums.")
    parser.add_argument("--stage", choices=("draft", "prepilot", "lock"), required=True,
                        help="draft (prepilot is its older name): a time-stamped copy with the open points listed; "
                             "lock: refuses while anything is open")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--root", type=Path, default=Path("."))
    args = parser.parse_args()
    result = build(args.root, args.out or Path(f"osf_bundle_{args.stage}"), args.stage)
    print(f"Wrote {result['folder']} and {result['zip']}")
    for folder, names in result["files"].items():
        print(f"  {folder}: {len(names)} files")
    print(f"Attach to the OSF draft from {result['folder']}/osf_upload:")
    for question, names in result["upload"].items():
        print(f"  {question}: {', '.join(names)}")
    if result["open_points"]:
        print("Open points before the registration:\n- " + "\n- ".join(result["open_points"]))


if __name__ == "__main__":
    main()
