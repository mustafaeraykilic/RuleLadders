"""Check the core models' result files against the registered design before the GPU instance is destroyed.

Standard library only, so it runs on the Vast instance as well as on a copy of the archives.

    python3 scripts/verify_vast.py [RESULTS_DIR] [--vignettes data/vignettes_full.jsonl] [--manifest data/MANIFEST.json]

For every file the design calls for, it checks: the exact set of (arm, format, case, run) keys, no duplicates, no
server failures, one model and one revision per file, the locked case file's hash, the system prompt's hash, the
decoding settings of each arm, the seed of each run, and that the .meta.json, versions and server log are there.
It reads only bookkeeping fields: no answer is scored or looked at.
"""
from __future__ import annotations

import argparse
import collections
import glob
import hashlib
import json
import os
import sys
import tarfile

MODEL_OUTCOMES = ("tool_loop_not_finished",)
SEED = 20261216
MAIN_ARMS = ("closed_book", "calc_tool", "rule_supplied", "rule_plus_thinking")
THINK_ARMS = ("rule_plus_thinking", "think_only", "rule_think", "tool_think")
MODELS = {
    "main_medgemma2_26b": ("google/medgemma-2-26B-A4B-it", "all"),
    "main_gemma4_26b": ("google/gemma-4-26B-A4B-it", "formats"),
    "main_medgemma2_e4b": ("google/medgemma-2-E4B-it", "all"),
    "main_gemma4_e4b": ("google/gemma-4-E4B-it", "formats"),
}
# part: (arms, format, subset, runs, temperature)
PARTS = {
    "": (MAIN_ARMS, "standard", "all", 3, 1.0),
    "_order_first": (("closed_book", "rule_supplied"), "order_first", "near", 3, 1.0),
    "_order_only": (("closed_book", "rule_supplied"), "order_only", "near", 3, 1.0),
    "_condition_written": (("closed_book", "rule_supplied"), "condition_written", "near", 3, 1.0),
    "_greedy": (("closed_book", "rule_supplied"), "standard", "near", 1, 0.0),
    "_cells": (("think_only", "rule_only", "rule_think", "tool_think"), "standard", "near", 3, 1.0),
    "_defer": (("closed_book", "rule_supplied"), "defer_option", "near_anchor", 3, 1.0),
}
FORMAT_PARTS = ("", "_order_first", "_order_only", "_condition_written", "_greedy")


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def subset_ids(items: list[dict], subset: str) -> list[str]:
    if subset == "all":
        return [i["vignette_id"] for i in items]
    keep = ("near_cutoff", "anchor") if subset == "near_anchor" else ("near_cutoff",)
    return [i["vignette_id"] for i in items if i.get("control_type") == "ladder" and any(i.get(k) for k in keep)]


def check_file(path: str, model: str, part: tuple, items: list[dict], case_sha: str, prompts: dict) -> list[str]:
    arms, fmt, subset, runs, temp = part
    problems: list[str] = []
    expected = {(a, fmt, v, r) for a in arms for v in subset_ids(items, subset) for r in range(1, runs + 1)}
    seen: collections.Counter = collections.Counter()
    revisions, versions, served = set(), set(), collections.Counter()
    fails, loops, cut, thinking, bad = collections.Counter(), 0, 0, 0, collections.Counter()
    first = last = None
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                bad["unreadable line"] += 1
                continue
            key = (r.get("arm"), r.get("format", "standard"), r.get("vignette_id"), int(r.get("replicate", -1)))
            seen[key] += 1
            err = r.get("api_error")
            if err and err not in MODEL_OUTCOMES:
                fails[str(err).split(":")[0][:60]] += 1
            loops += err in MODEL_OUTCOMES
            cut += r.get("finish_reason") == "length"
            thinking += bool(r.get("thought_trace"))
            revisions.add(r.get("model_revision"))
            versions.add(r.get("harness_version"))
            served[r.get("served_model")] += 1
            ts = r.get("timestamp_utc")
            first = ts if first is None or ts < first else first
            last = ts if last is None or ts > last else last
            d = r.get("decoding") or {}
            arm = r.get("arm")
            want = {"temperature": temp, "top_p": 0.95, "top_k": 64,
                    "max_tokens": 16384 if arm in THINK_ARMS else 8192, "enable_thinking": arm in THINK_ARMS}
            for k, v in want.items():
                if d.get(k) != v:
                    bad[f"decoding.{k}={d.get(k)!r} (want {v!r})"] += 1
            if r.get("model") != model:
                bad[f"model={r.get('model')}"] += 1
            if r.get("vignettes_sha256") != case_sha:
                bad["case file hash differs from the manifest"] += 1
            if r.get("mock"):
                bad["mock reply"] += 1
            if r.get("seed") != SEED + key[3]:
                bad["seed is not 20261216 + run"] += 1
            if prompts and r.get("system_prompt_sha256") != prompts.get(f"{key[1]}_wording{r.get('prompt_variant', 0)}"):
                bad["system prompt hash differs from the manifest"] += 1
    dupes = sum(c - 1 for c in seen.values() if c > 1)
    missing, extra = expected - set(seen), set(seen) - expected
    rows = sum(seen.values())
    line = (f"{os.path.basename(path)}: {rows} rows, expected {len(expected)}; missing {len(missing)}, extra {len(extra)}, "
            f"duplicates {dupes}; server failures {sum(fails.values())}; model's tool loops {loops}; "
            f"cut off at the limit {cut}; with thinking text {thinking}; {first} .. {last}")
    print("  " + line)
    print(f"    revision {sorted(map(str, revisions))}; harness {sorted(map(str, versions))}; served {dict(served)}")
    if missing:
        problems.append(f"{os.path.basename(path)}: {len(missing)} replies missing, e.g. {sorted(missing)[:3]}")
    if extra:
        problems.append(f"{os.path.basename(path)}: {len(extra)} replies not in the design, e.g. {sorted(extra)[:3]}")
    if dupes:
        problems.append(f"{os.path.basename(path)}: {dupes} duplicate replies")
    if fails:
        problems.append(f"{os.path.basename(path)}: server failures {dict(fails)}")
    if len(revisions) != 1 or None in revisions:
        problems.append(f"{os.path.basename(path)}: revisions {revisions}")
    if versions != {"1.5.5"}:
        problems.append(f"{os.path.basename(path)}: harness versions {versions}")
    for k, v in bad.items():
        problems.append(f"{os.path.basename(path)}: {v} x {k}")
    for extra_file in (path + ".meta.json",):
        if not os.path.exists(extra_file):
            problems.append(f"missing {os.path.basename(extra_file)}")
        else:
            meta = json.load(open(extra_file, encoding="utf-8"))
            if meta.get("vignettes_sha256") != case_sha:
                problems.append(f"{os.path.basename(extra_file)}: case file hash differs")
    return problems


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("results", nargs="?", default="results")
    p.add_argument("--vignettes", default="data/vignettes_full.jsonl")
    p.add_argument("--manifest", default="data/MANIFEST.json")
    p.add_argument("--archives", nargs="*", default=sorted(glob.glob("/workspace/main_*.tar.gz")))
    p.add_argument("--only", nargs="*", default=list(MODELS))
    a = p.parse_args()
    manifest = json.load(open(a.manifest, encoding="utf-8"))
    case_sha = manifest["sha256"]["vignettes_full.jsonl"]
    prompts = manifest.get("prompt_sha256", {})
    actual = sha256(a.vignettes)
    print(f"case file {a.vignettes}: {actual[:16]} (manifest {case_sha[:16]})")
    problems = [] if actual == case_sha else ["the case file here differs from the manifest"]
    items = [json.loads(l) for l in open(a.vignettes, encoding="utf-8") if l.strip()]
    for name in a.only:
        model, sub = MODELS[name]
        parts = [k for k in PARTS if sub == "all" or k in FORMAT_PARTS]
        total = 0
        print(f"{name} ({model}, {sub})")
        for k in parts:
            path = os.path.join(a.results, f"{name}{k}.jsonl")
            if not os.path.exists(path):
                problems.append(f"missing {os.path.basename(path)}")
                print(f"  {os.path.basename(path)}: MISSING")
                continue
            total += sum(1 for l in open(path, encoding="utf-8") if l.strip())
            problems += check_file(path, model, PARTS[k], items, case_sha, prompts)
        for extra in ("_versions.txt", "_vllm.log"):
            if not os.path.exists(os.path.join(a.results, name + extra)):
                problems.append(f"missing {name}{extra}")
        print(f"  total rows {total}")
    for arc in a.archives:
        print(f"archive {arc}: sha256 {sha256(arc)}")
        with tarfile.open(arc, "r:gz") as t:
            for m in t.getmembers():
                if not m.isfile():
                    continue
                local = os.path.join(a.results, os.path.basename(m.name))
                inner = hashlib.sha256(t.extractfile(m).read()).hexdigest()
                if not os.path.exists(local):
                    problems.append(f"{arc}: {m.name} has no copy in {a.results}")
                elif inner != sha256(local) and not m.name.endswith(("main_driver.log",)):
                    problems.append(f"{arc}: {m.name} differs from {local}")
    print("\nPROBLEMS:" if problems else "\nALL CHECKS PASSED")
    for x in problems:
        print("  - " + x)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
