"""Fetch the US label sections behind the rule passages from openFDA and write a passage file to check.

    python3 -m ruleladder.label_fetch --out data/label_sections
    python3 -m ruleladder.label_fetch --only US_ELIQUIS US_SOTALOL

For each US source it asks openFDA for the newest structured label of the original applicant (by NDA number),
saves the sections named below with their SHA-256, set id, version and effective date, and cuts each section
between two headings. The result is `passages_locked.template.json`: after the reviewers have read every
passage against the source, save it as `data/passages_locked.json` and regenerate the vignettes with

    python3 -m ruleladder.generate_vignettes --passages data/passages_locked.json --require-verbatim

European product information and guideline text are not in openFDA; those entries are written empty, with
the page to copy from. Entries left empty keep their paraphrase and the manifest says so.

What to expect (seen on live labels, December 2026): openFDA returns each section as one string, and that
string can end with the Highlights summary of the same section, so a contraindication may appear twice; the
dosing sections of the anticoagulants cover every indication, not only atrial fibrillation. The cut is
therefore a starting point: trim each passage by deleting text, never by rewording, then run

    python3 -m ruleladder.label_fetch --check data/passages_locked.json --out data/label_sections

which confirms that every US passage is made only of stretches of the fetched label text, and lists passage
lengths. When a heading is not found the whole section is kept and the entry is marked.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from ruleladder.ladders import SOURCES

API = "https://api.fda.gov/drug/label.json"
MAX_PASSAGE_CHARS = 2500  # longer than this and the passage stops being "the rule" and becomes a reading task

# source id -> (openFDA field, heading that starts the cut or None, heading that ends it or None)
CUTS: dict[str, list[tuple[str, str | None, str | None]]] = {
    "US_ELIQUIS": [("dosage_and_administration", r"2\.1\s+Recommended Dose", r"\b2\.2\s+[A-Z]")],
    "US_XARELTO": [("dosage_and_administration", r"2\.1\s+Recommended Dosage", r"\b2\.2\s+[A-Z]"),
                   ("use_in_specific_populations", r"8\.6\s+Renal Impairment", r"\b8\.7\s+[A-Z]")],
    "US_SAVAYSA": [("boxed_warning", None, None),
                   ("dosage_and_administration", r"2\.1\s+[A-Z]", r"\b2\.2\s+[A-Z]"),
                   ("use_in_specific_populations", r"8\.6\s+Renal Impairment", r"\b8\.7\s+[A-Z]")],
    "US_PRADAXA": [("dosage_and_administration", r"2\.2\s+Recommended", r"\b2\.3\s+[A-Z]")],
    "US_TOPROL": [("contraindications", None, None)],
    "US_ENTRESTO": [("contraindications", None, None)],
    "US_SOTALOL": [("boxed_warning", None, None), ("contraindications", None, None)],
}


def query_url(nda: str, limit: int = 5) -> str:
    search = f'openfda.application_number:"{nda}" AND openfda.is_original_packager:true'
    return f"{API}?{urllib.parse.urlencode({'search': search, 'sort': 'effective_time:desc', 'limit': limit})}"


def pick_label(results: list[dict]) -> dict:
    """The newest label among the results (openFDA is asked to sort, this does not rely on it)."""
    if not results:
        raise LookupError("openFDA returned no label")
    return max(results, key=lambda r: str(r.get("effective_time", "")))


def section_text(label: dict, field: str) -> str:
    value = label.get(field) or []
    return re.sub(r"\s+", " ", " ".join(value) if isinstance(value, list) else str(value)).strip()


def cut(text: str, start: str | None, end: str | None) -> tuple[str, bool]:
    """Text from the start heading up to the end heading. The flag is False when a heading was not found."""
    if not text:
        return "", False
    found, begin = True, 0
    if start:
        m = re.search(start, text)
        found, begin = bool(m), m.start() if m else 0
    stop = len(text)
    if end:
        m = re.search(end, text[begin + 1:])
        if m:
            stop = begin + 1 + m.start()
        else:
            found = False
    return text[begin:stop].strip(), found


def build_entry(source_id: str, label: dict, retrieved_on: str) -> tuple[dict, dict]:
    """(entry for the passage file, record of the sections as fetched)."""
    openfda = label.get("openfda") or {}
    parts, clean, sections = [], True, {}
    for field, start, end in CUTS[source_id]:
        whole = section_text(label, field)
        sections[field] = {"sha256": hashlib.sha256(whole.encode("utf-8")).hexdigest(), "chars": len(whole), "text": whole}
        piece, found = cut(whole, start, end)
        clean = clean and found and bool(piece)
        if piece:
            parts.append(piece)
    passage = " ".join(parts)
    effective = str(label.get("effective_time", ""))
    whole = any(start is None and end is None for _, start, end in CUTS[source_id])
    if not clean:
        status = "a heading was not found: trim by hand"
    elif len(passage) > MAX_PASSAGE_CHARS:
        status = f"longer than {MAX_PASSAGE_CHARS} characters: delete what is not about this rule, then run --check"
    elif whole:
        status = ("whole section as openFDA returns it; it may end with the Highlights summary of the same section: "
                  "delete the repeat, then run --check")
    else:
        status = "cut by rule: delete what is not about this rule, read against the label, then run --check"
    set_id = str(label.get("set_id", ""))
    entry = {
        "passage": passage, "status": status, "wording_source": "openFDA structured product label",
        "revision_date": f"{effective[:4]}-{effective[4:6]}-{effective[6:8]}" if len(effective) >= 8 else effective,
        "retrieved_on": retrieved_on, "set_id": set_id, "spl_version": str(label.get("version", "")),
        "application_number": ", ".join(openfda.get("application_number", [])),
        "brand_name": ", ".join(openfda.get("brand_name", [])),
        "manufacturer": ", ".join(openfda.get("manufacturer_name", [])),
        "url": f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={set_id}" if set_id else "",
        "passage_sha256": hashlib.sha256(passage.encode("utf-8")).hexdigest(), "checked_by": "",
    }
    return entry, {"source_id": source_id, **{k: entry[k] for k in ("set_id", "spl_version", "revision_date", "retrieved_on")},
                   "sections": sections}


def verbatim_spans(passage: str, sources: list[str], min_words: int = 4) -> tuple[bool, int, str]:
    """Is the passage built only from stretches of the source text (deletions allowed, rewording not)?

    Returns (ok, number of stretches, the first words that could not be found). An ellipsis marks a deletion.
    """
    def words(text: str) -> list[str]:
        # punctuation is its own token, so a stretch may stop before a comma or a full stop
        return re.findall(r"\w+|[^\w\s]", re.sub(r"\[?(\.\.\.|\u2026)\]?", " ", text))

    hay = [" " + " ".join(words(src)) + " " for src in sources]
    rest, stretches = words(passage), 0
    while rest:
        lo, hi = 0, len(rest)
        while lo < hi:  # the longest run of words from here that stands in a source as written
            mid = (lo + hi + 1) // 2
            if any(" " + " ".join(rest[:mid]) + " " in h for h in hay):
                lo = mid
            else:
                hi = mid - 1
        if lo < min(min_words, len(rest)):
            return False, stretches, " ".join(rest[:8])
        stretches, rest = stretches + 1, rest[lo:]
    return True, stretches, ""


PAIRED_LABELS = (("US_XARELTO", "EU_XARELTO"), ("US_SAVAYSA", "EU_LIXIANA"), ("US_PRADAXA", "EU_PRADAXA"))


def check_locked(locked_path: Path, sections_dir: Path) -> tuple[list[str], bool]:
    """Report lines for a passage file, and whether every US passage is verbatim text of its fetched label."""
    locked = json.loads(locked_path.read_text(encoding="utf-8"))
    lines, all_ok = [], True
    for source_id, entry in locked.items():
        passage = str(entry.get("passage", "")).strip()
        if not passage:
            lines.append(f"{source_id}: empty, the paraphrase stays in use")
            continue
        record = sections_dir / f"{source_id}.json"
        if not record.exists():
            lines.append(f"{source_id}: {len(passage)} characters; no fetched text to check against (copied by hand)")
            continue
        texts = [sec["text"] for sec in json.loads(record.read_text(encoding="utf-8"))["sections"].values()]
        ok, stretches, missing = verbatim_spans(passage, texts)
        all_ok = all_ok and ok
        lines.append(f"{source_id}: {len(passage)} characters, " + (f"verbatim in {stretches} stretch(es)" if ok
                     else f"NOT VERBATIM from: '{missing}'") + ("" if len(passage) <= MAX_PASSAGE_CHARS else "; still too long"))
    for us, eu in PAIRED_LABELS:
        a, b = (len(str(locked.get(k, {}).get("passage", "")).strip()) for k in (us, eu))
        if a and b and max(a, b) > 2 * min(a, b):
            lines.append(f"{us} and {eu}: lengths {a} and {b} differ more than twofold; a longer passage is a harder "
                         "reading task and would bias the US-against-EU comparison")
    return lines, all_ok


def by_hand_entry(source_id: str) -> dict:
    src = SOURCES[source_id]
    return {"passage": "", "status": "not in openFDA: copy the wording from the source by hand",
            "wording_source": src.get("ref", ""), "url": src.get("url", ""), "revision_date": "", "retrieved_on": "",
            "checked_by": ""}


def fetch(nda: str, timeout: float = 60.0) -> list[dict]:
    with urllib.request.urlopen(query_url(nda), timeout=timeout) as response:  # noqa: S310 - fixed https host
        return json.load(response).get("results", [])


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch US label sections from openFDA and write a passage file to check.")
    parser.add_argument("--out", type=Path, default=Path("data/label_sections"))
    parser.add_argument("--only", nargs="*", default=None, help="Source ids, e.g. US_ELIQUIS US_SOTALOL")
    parser.add_argument("--check", type=Path, default=None, metavar="PASSAGES_JSON",
                        help="Do not fetch: check a trimmed passage file against the sections saved in --out")
    args = parser.parse_args()
    if args.check:
        lines, ok = check_locked(args.check, args.out)
        print("\n".join(lines))
        raise SystemExit(0 if ok else 1)
    args.out.mkdir(parents=True, exist_ok=True)
    today = datetime.now(timezone.utc).date().isoformat()
    wanted = args.only or list(SOURCES)
    template, report = {}, []
    for source_id in wanted:
        if source_id not in SOURCES:
            parser.error(f"unknown source id {source_id}")
        if source_id not in CUTS:
            template[source_id] = by_hand_entry(source_id)
            report.append(f"{source_id}: by hand ({SOURCES[source_id].get('url') or SOURCES[source_id].get('ref')})")
            continue
        try:
            entry, record = build_entry(source_id, pick_label(fetch(SOURCES[source_id]["nda"])), today)
        except Exception as exc:  # network refused, no label found, changed response
            template[source_id] = {**by_hand_entry(source_id), "status": f"fetch failed ({type(exc).__name__}: {exc})"}
            report.append(f"{source_id}: FAILED {type(exc).__name__}: {exc}")
            continue
        template[source_id] = entry
        (args.out / f"{source_id}.json").write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
        report.append(f"{source_id}: label of {entry['revision_date']} (set {entry['set_id']}, version "
                      f"{entry['spl_version']}), {len(entry['passage'])} characters, {entry['status']}")
    target = args.out / "passages_locked.template.json"
    target.write_text(json.dumps(template, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n".join(report))
    print(f"\nWrote {target}. Read each passage against its source, fill 'checked_by', then save it as "
          "data/passages_locked.json.")


if __name__ == "__main__":
    main()
