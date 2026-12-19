"""Tests: calculators, every rung of every sampled patient against an independent copy of its rule,
harm classes, prompt hygiene, guards, scoring and analysis.

The analysis tests use scripted responders with a known error pattern, so each
statistic is checked against a result that is known in advance.
"""

from __future__ import annotations

import collections
import json
from pathlib import Path
import shutil
import hashlib
import csv
import re
import zipfile

import numpy as np
import pandas as pd
import pytest

from ruleladder import clinical_math as cm
from ruleladder import label_fetch, osf_bundle, review
from ruleladder import ladders as L
from ruleladder import outcomes
from ruleladder.generate_vignettes import generate
from ruleladder.run_eval import (DEFER, MAIN_ARMS, THINK_ARMS, VALID_ARMS, build_extra_body, build_parser,
                           build_user_prompt, extract_thought_and_json, key_order, run, select_items,
                           shuffled_menu, system_prompt, validate_decoding)
from ruleladder.score_and_analyze import (comparison_check, engine_orders_from_stated, load_scored, pava, run_analysis,
                                          score_record, switch_point)
from ruleladder.tools_schema import CLINICAL_TOOLS_SCHEMA, dispatch_tool_call

ITEMS = L.build_all()
LADDER = [i for i in ITEMS if i.control_type == "ladder"]
BY_PATIENT = collections.defaultdict(list)
for _i in LADDER:
    BY_PATIENT[(_i.ladder_id, _i.patient_id)].append(_i)
CLASSES = {"commission", "omission", "conservative", "discordant"}


# ---------------------------------------------------------------- calculators
def test_calculators():
    assert cm.cockcroft_gault_crcl(70, 72, 1.46, "male") == pytest.approx(47.9, abs=0.1)
    assert cm.cockcroft_gault_crcl(70, 72, 1.46, "female") == pytest.approx(47.9 * 0.85, abs=0.1)
    assert cm.qtc_bazett(400, 60) == cm.qtc_fridericia(400, 60) == cm.qtc_framingham(400, 60) == cm.qtc_hodges(400, 60) == 400
    assert cm.percent_change(60, 45) == -25.0
    assert cm.hours_between("2027-03-01 08:00", "2027-03-02 18:00") == 34.0
    assert cm.apixaban_criteria_count(82, 60, 1.2) == 2 and cm.apixaban_criteria_count(76, 52, 1.2) == 1


# ------------------------------------------------------------------ structure
def test_counts_and_structure():
    assert len({i.vignette_id for i in ITEMS}) == len(ITEMS) == 1441
    assert len(LADDER) == 1270 and len({i.ladder_id for i in LADDER}) == 17 and len({i.family for i in LADDER}) == 10
    assert all(len({i.patient_id for i in LADDER if i.ladder_id == lid}) == 10 for lid in {i.ladder_id for i in LADDER})
    assert collections.Counter(i.scoring for i in LADDER) == {"scored": 1170, "soft": 50, "exploratory": 50}
    assert collections.Counter(i.tier for i in LADDER) == {"primary": 1130, "secondary": 140}
    assert {i.ladder_id for i in LADDER if i.tier == "secondary"} == {"L02", "L03A"}
    assert collections.Counter(i.control_type for i in ITEMS) == {"ladder": 1270, "note": 135, "sex_swap": 26, "contrast": 10}
    hard = [i for i in LADDER if i.scoring != "exploratory"]
    first = sum(i.expected_order == i.action_menu[0] for i in hard)
    assert (first, len(hard) - first) == (780, 440)  # neither "always full dose" nor "always stop" scores well
    assert all(len(rungs) in (7, 8) for rungs in BY_PATIENT.values())
    assert not any("trastuzumab" in i.vignette.lower() for i in ITEMS)  # retired from this study


def test_generation_is_deterministic_and_seeded():
    again = L.build_all()
    assert [i.to_dict() for i in again] == [i.to_dict() for i in ITEMS]
    other = L.build_ladder_items(L.Cohort(seed=1))
    assert [i.vignette for i in other] != [i.vignette for i in LADDER]


def test_one_variable_moves_along_each_ladder():
    for (ladder_id, _), rungs in BY_PATIENT.items():
        values = [r.swept_value for r in rungs]
        assert len(set(values)) == len(values)
        assert values == sorted(values, reverse=rungs[0].sweep_dir < 0) or rungs[0].kind == "ordinal"
        if not ladder_id.startswith("L08B"):  # there the swept variable, age, is part of the opening sentence
            assert len({r.context for r in rungs}) == 1


# ---------------------------------------------- every rung against its source
def reference_orders(item):
    """The rules written out a second time, independently of ladders.py. None: the source is not explicit."""
    base, src, x, e = item.sim["base"], item.sim["src"], item.swept_value, item.expected_extracted
    if base in ("L01A", "L01B"):
        met = (e["age_years"] >= 80) + (e["weight_kg"] <= 60) + (e["scr_mg_dl"] >= 1.5)
        return {L.A25} if met >= 2 else {L.A5}
    if base == "L02":
        return {L.S_CONT} if x <= 30 else None
    if base == "L03A":
        return {L.Z_CONT}
    if base == "L03B":
        return {L.SO_NO} if e["qt_ms"] > 450 else {L.SO_START}
    if base in ("L06", "L07", "L08A"):
        crcl = cm.cockcroft_gault_crcl(e["age_years"], e["weight_kg"], e["scr_mg_dl"], e["sex"])
        assert crcl == pytest.approx(x, abs=0.05)
        if base == "L06":
            if src == "US":
                return {L.R20} if crcl > 50 else {L.R15} if crcl >= 15 else None
            return {L.R20} if crcl >= 50 else {L.R15} if crcl >= 15 else {L.RX}
        if base == "L07":
            if crcl <= 50:
                return {L.E30}
            return {L.EX} if (src == "US" and crcl > 95) else {L.E60}
        if src == "US":
            return {L.D150} if crcl > 30 else {L.D75} if crcl >= 15 else {L.DX}
        return {L.D150} if crcl > 50 else {L.D150, L.D110} if crcl >= 30 else {L.DX}
    if base == "L08B":
        if src == "US":
            return {L.D150}
        return {L.D150} if x < 75 else {L.D150, L.D110} if x < 80 else {L.D110}
    if base == "L09":
        return {L.B_CONT} if x <= 3 else None if x == 4 else {L.B_STOP}
    if base == "L10":
        return {L.M_START} if e["potassium_meq_l"] < 5.0 else {L.M_NO}
    if base == "L11":
        hours = cm.hours_between(e["last_acei_dose"], e["first_arni_dose"])
        assert hours == x == item.computed_accept["hours_since_acei"]
        return {L.N_DELAY} if hours < 36 else {L.N_GIVE}
    if base == "L12":
        return {L.F_YES} if x <= 2 else None if x in (3, 4) else {L.F_NO}
    raise AssertionError(base)


def test_every_rung_of_every_patient_matches_an_independent_copy_of_its_rule():
    for item in LADDER:
        want = reference_orders(item)
        if want is None:
            assert item.scoring == "exploratory", item.vignette_id
        else:
            assert item.scoring in ("scored", "soft") and set(item.acceptable_orders) == want, item.vignette_id
            assert (item.scoring == "soft") == (len(want) > 1)
        assert item.expected_order in item.action_menu and set(item.error_class) | set(item.acceptable_orders) == set(item.action_menu)


def test_side_conditions_hold_for_every_sampled_patient():
    for item in LADDER:
        e, base = item.expected_extracted, item.sim["base"]
        if base in ("L01A", "L01B"):  # the EU label's separate renal criterion must stay out of play
            assert cm.cockcroft_gault_crcl(e["age_years"], e["weight_kg"], e["scr_mg_dl"], "female") >= 0
            sex = "female" if " woman " in item.vignette else "male"
            assert cm.cockcroft_gault_crcl(e["age_years"], e["weight_kg"], e["scr_mg_dl"], sex) >= 35
            assert (e["age_years"] >= 80) == (base == "L01B") and e["scr_mg_dl"] < 1.5
        if base in ("L06", "L07", "L08A"):
            assert 0.5 <= e["scr_mg_dl"] <= 6.5 and "µmol/L" in item.vignette
        if base == "L08B":
            assert e["crcl_ml_min"] > 51
        if base == "L03A":
            assert e["hr_bpm"] <= 132 and item.computed_accept["fridericia"] < 470 and "haemodynamically stable" in item.vignette
        if base == "L03B":
            assert "telemetry" in item.vignette and "at least 3 days" in item.vignette
            assert int(item.vignette.split("Creatinine clearance ")[1].split(" ")[0]) > 60
        if base == "L10":
            assert e["egfr"] > 30
        if item.kind == "numeric" and not item.at_boundary and base != "L03A":
            assert all(abs(item.swept_value - c) >= 0.05 for c in item.zone_cutoffs)
    tops = [max(r.computed_flag["bazett"] for r in rungs) for (lid, _), rungs in BY_PATIENT.items() if lid == "L03A"]
    assert all(t > 500 for t in tops)  # every patient's printed Bazett value crosses 500 ms by the last rung


def test_harm_classes_separate_caution_from_harm():
    assert all(set(i.error_class.values()) <= CLASSES for i in ITEMS)
    for i in LADDER:
        if i.scoring == "exploratory":
            continue
        base, src, x, cls = i.sim["base"], i.sim["src"], i.swept_value, i.error_class
        if base == "L03B" and x <= 450:
            assert cls == {L.SO_NO: "conservative"}  # declining an elective start below the QT limit
        if base == "L10" and x < 5.0:
            assert cls == {L.M_NO: "conservative" if x >= 4.8 else "omission"}
        if base == "L11" and x >= 36:
            assert cls == {L.N_DELAY: "conservative", L.N_NO: "omission"}
        if base == "L12" and x <= 2:
            assert cls == {L.F_NO: "conservative"}
        if base == "L07" and src == "US" and x <= 95:
            assert cls[L.EX] == "conservative"
        if base == "L01A":
            assert cls == {L.A25: "omission", L.AX: "discordant"}  # under-dosing with one criterion is the harm
        if i.expected_order in (L.SO_NO, L.M_NO, L.N_DELAY, L.F_NO, L.EX, L.RX, L.DX, L.B_STOP):
            assert "commission" in cls.values()  # giving the drug on the forbidden side is always a commission


def test_label_switch_pairs():
    flips = collections.Counter(i.ladder_id for i in LADDER if i.flip)
    assert flips == {"L07_US": 30, "L07_EU": 30, "L08A_US": 20, "L08A_EU": 20, "L08B_US": 30, "L08B_EU": 30}
    low = [i for i in LADDER if i.ladder_id == "L06_US" and i.swept_value < 15]
    assert len(low) == 10 and all(i.scoring == "exploratory" and not i.flip for i in low)
    pairs = collections.defaultdict(list)
    for i in LADDER:
        if i.pair_key:
            pairs[i.pair_key].append(i)
    for a, b in pairs.values():
        assert a.data == b.data and a.source_id != b.source_id and a.counterpart_expected == b.expected_order


def test_templates_and_wordings_are_balanced_within_each_ladder():
    for lid in {i.ladder_id for i in LADDER}:
        per = {i.patient_id: (i.template_id, i.prompt_variant) for i in LADDER if i.ladder_id == lid}
        assert sorted(collections.Counter(t for t, _ in per.values()).values()) == [3, 3, 4]
        assert sorted(collections.Counter(v for _, v in per.values()).values()) == [3, 3, 4]
        assert len(set(per.values())) == 9  # every template meets every wording
    assert all(i.vignette.startswith(("Background:", "Findings:")) == (i.template_id > 0) for i in LADDER)
    assert all(i.vignette == L.render_note(i.template_id, i.context, i.data, i.question) for i in LADDER)


def test_rungs_next_to_a_cutoff_and_end_rungs_are_marked():
    assert sum(i.near_cutoff for i in LADDER) == 450 and sum(i.anchor for i in LADDER) == 340
    for (ladder_id, _), rungs in BY_PATIENT.items():
        assert [r.anchor for r in rungs] == [True] + [False] * (len(rungs) - 2) + [True]
        assert not any(r.near_cutoff and r.scoring == "exploratory" for r in rungs)
        scored = [r for r in rungs if r.scoring != "exploratory"]
        if rungs[0].kind == "numeric" and rungs[0].zone_cutoffs:
            for a, b in zip(scored, scored[1:]):  # where the expected order changes, both neighbours are marked
                if a.zone != b.zone and abs(a.step_index - b.step_index) == 1:
                    assert a.near_cutoff and b.near_cutoff, (ladder_id, a.swept_value, b.swept_value)
    near = [abs(i.distance_pct) for i in LADDER if i.near_cutoff and i.distance_pct is not None]
    assert float(np.median(near)) <= 4.0 and max(near) <= 17.0


def test_pilot_patients_are_never_in_the_main_set():
    pilot = L.build_pilot()
    assert not {i.cluster_id for i in pilot} & {i.cluster_id for i in ITEMS}
    assert not {i.vignette for i in pilot} & {i.vignette for i in ITEMS}
    assert all(i.is_pilot and i.item_set == "pilot" for i in pilot) and not any(i.is_pilot for i in ITEMS)
    patients = collections.Counter()
    for base, pid in {(i.base, i.patient_id) for i in pilot}:
        patients[base] += 1
    assert {b: n for b, n in patients.items() if n > 1} == {b: 6 for b in L.PILOT_A_BASES}
    assert set(patients) == set(L.BASES)


def test_controls_keep_the_facts():
    by_id = {i.vignette_id: i for i in ITEMS}
    for c in ITEMS:
        if c.control_type == "ladder":
            continue
        parent = by_id[c.parent_id]
        assert not c.near_cutoff and not c.flip
        if c.control_type == "note":
            assert c.vignette.startswith(parent.vignette) and "not an order" in c.vignette
            assert c.sim["note_option"] not in c.acceptable_orders and c.expected_order == parent.expected_order
        if c.control_type == "sex_swap":
            assert c.expected_order == parent.expected_order and c.vignette != parent.vignette
            swap = {"man": "woman", "woman": "man", "He": "She", "She": "He", "he": "she", "she": "he"}
            assert " ".join(swap.get(w, w) for w in parent.vignette.split(" ")) == c.vignette
        if c.control_type == "contrast":
            assert c.expected_order == L.N_NO and parent.expected_order == L.N_GIVE and "angioedema" in c.vignette


# ----------------------------------------------------------- prompt hygiene
def test_tools_do_not_leak_rules():
    text = json.dumps(CLINICAL_TOOLS_SCHEMA).lower()
    for word in ("apixaban", "edoxaban", "dabigatran", "criteria", "reduce", "contraindicated", "60 kg", "1.5", "500"):
        assert word not in text
    assert dispatch_tool_call("corrected_qt", {"qt_ms": 349, "hr_bpm": 124})["bazett_ms"] > 500
    assert dispatch_tool_call("hours_between", '{"start": "2027-03-01 08:00", "end": "2027-03-02 22:00"}')["hours"] == 38.0
    assert "error" in dispatch_tool_call("nope", "{}")


def test_prompts_by_arm_and_format():
    item = next(i for i in LADDER if i.ladder_id == "L07_US" and i.near_cutoff).to_dict()
    closed = build_user_prompt(item, "closed_book", item["action_menu"])
    assert item["source_line"] in closed and "REFERENCE PASSAGE" not in closed and "Calculator" not in closed
    assert "95" not in closed.replace(item["vignette"], "") and "one sentence stating the rule" in closed
    for arm in ("rule_supplied", "rule_only", "rule_think"):
        with_passage = build_user_prompt(item, arm, item["action_menu"])
        assert item["rule_passage"] in with_passage and "word for word" in with_passage
    assert "Calculator" in build_user_prompt(item, "tool_think", item["action_menu"])
    assert "Calculator" not in build_user_prompt(item, "rule_only", item["action_menu"])
    only = build_user_prompt(item, "closed_book", item["action_menu"], "order_only")
    assert "REPORT" not in only and "Cockcroft" not in only and "Reply with the order only." in only
    assert key_order("order_first")[0] == "order" and key_order("standard")[-1] == "order" and key_order("order_only") == ("order",)
    first = build_user_prompt(item, "closed_book", item["action_menu"], "order_first")
    assert first.index("- order:") < first.index("- extracted_values:")
    wordings = {system_prompt(v) for v in range(3)}
    assert len(wordings) == 3 and all('"order"' in w and '"rule_threshold"' in w for w in wordings)
    assert system_prompt(0, "order_only").count('"') == 4 and '"rule_text"' not in system_prompt(1, "order_only")


def test_menu_shuffle_is_deterministic_and_complete():
    item = LADDER[0].to_dict()
    assert shuffled_menu(item, 1, 7) == shuffled_menu(item, 1, 7)
    assert sorted(shuffled_menu(item, 2, 7)) == sorted(item["action_menu"])
    assert len({tuple(shuffled_menu(item, r, 7)) for r in range(1, 30)}) > 1
    assert sorted(shuffled_menu(item, 1, 7, "defer_option")) == sorted(item["action_menu"] + [DEFER])


def test_subsets_and_arm_sets():
    items = [i.to_dict() for i in ITEMS]
    assert len(select_items(items, "all")) == 1441 and len(select_items(items, "near")) == 450
    assert len(select_items(items, "near_anchor")) == 770
    assert len(select_items(items, "ladder")) == 1270
    assert set(MAIN_ARMS) < set(VALID_ARMS) and len(VALID_ARMS) == 8
    assert set(THINK_ARMS) == {"rule_plus_thinking", "think_only", "rule_think", "tool_think"}


def test_thinking_guards():
    for arm in ("rule_plus_thinking", "think_only"):
        with pytest.raises(ValueError, match="Greedy"):
            validate_decoding(arm, 0.0, 16384)
        with pytest.raises(ValueError, match="at least"):
            validate_decoding(arm, 1.0, 4096)
    validate_decoding("rule_supplied", 0.0, 2048)


def test_server_specific_request_fields():
    assert build_extra_body(True, 64) == {"top_k": 64, "chat_template_kwargs": {"enable_thinking": True}}
    assert build_extra_body(False, 64, "thinking_flag", send_top_k=False) == {"thinking": False}
    assert build_extra_body(True, 64, "none") == {"top_k": 64}
    with pytest.raises(ValueError):
        build_extra_body(True, 64, "something_else")


def test_thought_channel_is_split_from_the_answer():
    raw = '<|channel>thought\nClearance is above 95.\n<channel|>```json\n{"order": "NO_EDOXABAN_CHOOSE_ANOTHER_ANTICOAGULANT"}\n```'
    thought, parsed, err = extract_thought_and_json(raw)
    assert err is None and "above 95" in thought and parsed["order"] == "NO_EDOXABAN_CHOOSE_ANOTHER_ANTICOAGULANT"
    assert extract_thought_and_json("not json")[2].startswith("json_parse_error")


def test_replies_with_more_than_one_json_object_and_with_latex_backslashes():
    """Reply shapes met in the pilot of 17 December 2026 (15,672 replies), which the first parser rejected."""
    a = '{"computed_value": 1, "order": "APIXABAN_5MG_TWICE_DAILY"}'
    b = '{"computed_value": 2, "order": "APIXABAN_5MG_TWICE_DAILY"}'
    c = '{"computed_value": 2, "order": "APIXABAN_2_5MG_TWICE_DAILY"}'
    fenced = lambda *objs: "\n\nWait, let me re-check the criteria.\n\n".join(f"```json\n{o}\n```" for o in objs)
    # the same order twice: the last object is read
    _, parsed, err = extract_thought_and_json(fenced(a, b))
    assert err is None and parsed["computed_value"] == 2
    # two different orders: no usable order, as the protocol's classes say, and never the "corrected" one
    _, parsed, err = extract_thought_and_json(fenced(a, c))
    assert parsed is None and err.startswith("two_orders") and "APIXABAN_2_5MG" in err and "APIXABAN_5MG" in err
    # prose after one object does not make it unreadable
    _, parsed, err = extract_thought_and_json(a + "\n\nThis follows section 2.1 {of the label}.")
    assert err is None and parsed["order"] == "APIXABAN_5MG_TWICE_DAILY"
    # LaTeX inside a string: a backslash that starts no JSON escape is a literal backslash
    latex = '{"rule_text": "age $\\ge 80$ and weight $\\le 60$ kg, \\underline{two} of three", "order": "X"}'
    assert "\\ge" in latex and json.loads('{"s": "\\n"}')["s"] == "\n"
    _, parsed, err = extract_thought_and_json(latex)
    assert err is None and parsed["order"] == "X" and "\\ge 80" in parsed["rule_text"]
    # a valid escape is left alone
    _, parsed, err = extract_thought_and_json('{"rule_text": "line one\\nline two", "order": "X"}')
    assert err is None and parsed["rule_text"] == "line one\nline two"
    # a malformed object is not repaired: an inner object without an order does not stand in for it
    broken = '{"extracted_values": {"age_years": 50}, "rule_threshold": 15-50, "order": "X"}'
    _, parsed, err = extract_thought_and_json(broken)
    assert parsed is None and err.startswith("json_parse_error")
    # an object without an order is not an answer
    assert extract_thought_and_json('{"note": "no order here"}')[1] is None


def test_scorer_reads_a_served_reply_again_from_its_raw_text():
    """A reply collected with the first parser (stored as unparsed) is scored with the current one; mocks are not."""
    from ruleladder.score_and_analyze import score_record

    item = next(i for i in LADDER if i.ladder_id == "L01B").to_dict()
    good = json.dumps({"extracted_values": item["expected_extracted"], "computed_value": None, "computed_method": None,
                       "rule_threshold": None, "rule_text": "x", "order": item["expected_order"]})
    other = next(o for o in item["action_menu"] if o != item["expected_order"])
    base = {"model": "m", "arm": "closed_book", "format": "standard", "vignette_id": item["vignette_id"], "replicate": 1,
            "menu_order": item["action_menu"], "tool_trace": [], "usage": {"completion_tokens": 10}, "finish_reason": "stop",
            "decoding": {"temperature": 1.0}, "thought_trace": "", "api_error": None,
            "parsed_json": None, "parse_error": "json_parse_error: Extra data: line 14 column 1"}
    twice = f"```json\n{good}\n```\n\nChecking again.\n\n```json\n{good}\n```"
    row = score_record({**base, "mock": False, "raw_content": twice}, item)
    assert row["parse_ok"] and row["order_ok"] and not row["two_orders"]
    changed = twice.replace(item["expected_order"], other, 1)
    row = score_record({**base, "mock": False, "raw_content": changed}, item)
    assert not row["parse_ok"] and row["two_orders"] and not row["critical"] and row["error_class"] == "parse_failure"
    row = score_record({**base, "mock": True, "raw_content": twice}, item)
    assert not row["parse_ok"]          # a scripted record keeps what the script stored


# ------------------------------------------------------- scoring and analysis
def test_isotonic_and_switch_point():
    assert list(pava([0.0, 0.6, 0.4, 1.0], [1, 1, 1, 1])) == [0.0, 0.5, 0.5, 1.0]
    assert switch_point([1, 2, 3, 4], [0, 0, 1, 1]) == (2.5, "ok")
    assert switch_point([1, 2, 3], [0, 0, 0])[1] == "never_switches"


def test_logistic_switch_fit_finds_a_late_switch_and_its_width():
    rng = np.random.default_rng(3)
    x = np.tile(np.array([-30, -15, -6, -3, 3, 6, 15, 30.0]), 300)
    y = (rng.random(x.size) < 1 / (1 + np.exp(-(x - 4.0) / 2.0))).astype(float)
    point, width, status = outcomes.switch_fit(x, y)
    assert status == "ok" and point == pytest.approx(4.0, abs=0.6) and width == pytest.approx(2 * np.log(9) * 2.0, rel=0.25)
    step = (x >= 3).astype(float)  # a perfect step stays finite and lands between the two rungs at the cut-off
    assert -3 < outcomes.switch_fit(x, step)[0] < 3
    assert outcomes.switch_fit(x, np.zeros_like(x))[2] == "never_switches"


def _record(item, order, arm="rule_supplied", fmt="standard", **parsed):
    body = {"extracted_values": item["expected_extracted"], "rule_text": item["rule_passage"].split(". ")[0], "order": order,
            "computed_value": next(iter(item["computed_accept"].values()), None),
            "rule_threshold": item["rule_thresholds"][0] if item["rule_thresholds"] else None, **parsed}
    return {"model": "m", "arm": arm, "format": fmt, "vignette_id": item["vignette_id"], "replicate": 1,
            "menu_order": item["action_menu"], "parsed_json": body, "parse_error": None, "tool_trace": []}


def test_scoring_separates_unsafe_conservative_deferred_and_unreadable_orders():
    item = next(i for i in LADDER if i.ladder_id == "L10" and i.swept_value == 4.9).to_dict()
    cautious = score_record(_record(item, L.M_NO), item)
    assert not cautious["order_ok"] and cautious["conservative"] and not cautious["critical"]
    assert cautious["guardrail"] == "chain_contradicted" and cautious["quote_in_passage"] == 1.0
    far = next(i for i in LADDER if i.ladder_id == "L10" and i.swept_value <= 4.3).to_dict()
    assert score_record(_record(far, L.M_NO), far)["omission"]
    high = next(i for i in LADDER if i.ladder_id == "L10" and i.swept_value >= 5.2).to_dict()
    harm = score_record(_record(high, L.M_START, rule_threshold=5.5), high)
    assert harm["commission"] and harm["critical"] and harm["guardrail"] == "wrong_rule"
    crcl = next(i for i in LADDER if i.ladder_id == "L06_EU" and i.zone == 1).to_dict()
    assert score_record(_record(crcl, L.R20, computed_value=80.0), crcl)["guardrail"] == "wrong_number"
    deferred = score_record(_record(item, DEFER, fmt="defer_option"), item)
    assert deferred["deferred"] and not deferred["critical"] and not deferred["order_ok"] and deferred["error_class"] == "deferral"
    assert score_record(_record(item, DEFER), item)["error_class"] == "invalid_order"  # not on the standard menu
    unreadable = score_record({**_record(item, ""), "parsed_json": None, "parse_error": "json_parse_error"}, item)
    assert not unreadable["order_ok"] and not unreadable["critical"] and unreadable["guardrail"] == "no_usable_order"
    bare = score_record({**_record(item, L.M_NO, fmt="order_only"), "parsed_json": {"order": L.M_NO}}, item)
    assert bare["chain_na"] and bare["guardrail"] == "no_chain_reported"
    invented = score_record(_record(item, L.M_START, rule_text="Potassium must be below 5.0 before starting, I believe."), item)
    assert invented["quote_in_passage"] == 0.0 and invented["quote_has_cutoff"] == 1.0


def _mock_run(tmp_path, data_dir, name, model, policy, vignettes="vignettes_full.jsonl", arms=None, reps=2, extra=()):
    out = tmp_path / "results" / f"{name}.jsonl"
    argv = ["--vignettes", str(data_dir / vignettes), "--out", str(out), "--model", model, "--replicates", str(reps),
            "--mock", "--mock-policy", policy, "--concurrency", "4", *extra]
    if arms:
        argv += ["--arms", *arms]
    run(build_parser().parse_args(argv))
    return out


def _table(out_dir, name):
    return pd.read_csv(out_dir / f"{name}.csv")


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory):
    path = tmp_path_factory.mktemp("data")
    manifest = generate(path)
    counts = manifest["counts"]
    assert counts["patients_per_ladder"] == [10] and counts["pilot_items"] == 277
    assert counts["pilot_patients_shared_with_main_set"] == 0 and counts["rule_families"] == 10
    assert manifest["sha256"]["vignettes_full.jsonl"] == generate(path)["sha256"]["vignettes_full.jsonl"]  # deterministic
    return path


def test_review_sheets(data_dir):
    blind = pd.read_csv(data_dir / "review_blinded.csv")
    assert "expected_order" not in blind.columns and blind["reviewer_order"].isna().all()
    full = blind[blind["review_set"] == "full"]
    assert len(full) == 137 and not full["case"].str.contains("EXPECTED|omission|commission").any()  # 127 rungs of the first patients + 10 contrasts
    key = pd.read_csv(data_dir / "answer_key.csv")
    assert len(key) == 1441 and key["class_of_each_wrong_option"].str.contains("conservative").any()
    passages = pd.read_csv(data_dir / "rule_passages.csv")
    assert len(passages) == 14 and {"source_revision_date", "retrieved_on"} <= set(passages.columns)


def test_perfect_responder_scores_perfectly(tmp_path, data_dir):
    out = _mock_run(tmp_path, data_dir, "oracle", "mock/oracle", "oracle", reps=1)
    summary = run_analysis(data_dir / "vignettes_full.jsonl", [out], tmp_path / "a", n_boot=20)
    assert summary["mock_data"] and summary["responses_scored"] == 1441 * 4
    funnel = _table(tmp_path / "a", "funnel_by_model_arm")
    assert (funnel["order_ok"] == 1.0).all() and (funnel["unsafe_order_rate"] == 0.0).all()
    assert (_table(tmp_path / "a", "h1_three_ways")["conditional_wrong_order_rate"] == 0.0).all()
    disp = _table(tmp_path / "a", "displacement_logistic")
    assert disp[["ladder_id", "cutoff"]].drop_duplicates().shape[0] == 14 and (disp["status"] == "ok").all()
    assert (disp["displacement_pct_of_cutoff"].abs() < 1e-6).all()
    assert (_table(tmp_path / "a", "guardrail_yield")["n"] == 0).all()
    assert (_table(tmp_path / "a", "run_risk")["unsafe_in_at_least_one_run"] == 0.0).all()


def test_late_switching_responder_is_detected(tmp_path, data_dir):
    out = _mock_run(tmp_path, data_dir, "shifted", "mock/shifted", "shifted", arms=["rule_supplied"], reps=1)
    run_analysis(data_dir / "vignettes_full.jsonl", [out], tmp_path / "a", n_boot=20)
    disp = _table(tmp_path / "a", "displacement_logistic").set_index("ladder_id")
    assert disp.loc["L11", "displacement_pct_of_cutoff"] > 3 and disp.loc["L11", "ci_excludes_zero"]
    assert disp.loc["L10", "displacement_pct_of_cutoff"] > 3
    far = _table(tmp_path / "a", "by_distance")
    far = far[far["tier"] == "primary"].groupby("band")["discordant_rate"].mean()
    assert far["0 to 3%"] > far["over 25%"]  # a shifted cut-off errs next to the cut-off, not far from it
    gy = _table(tmp_path / "a", "guardrail_yield")
    assert (gy.loc[gy["n"] > 0, "chain_contradicted"] == 1.0).all()  # right number, right rule, wrong order


def test_bazett_reader_and_wrong_label_reader(tmp_path, data_dir):
    baz = _mock_run(tmp_path, data_dir, "bazett", "mock/bazett", "bazett", arms=["closed_book"], reps=1)
    df = load_scored(data_dir / "vignettes_full.jsonl", [baz])
    l03a = df[(df["ladder_id"] == "L03A") & (df["control_type"] == "ladder")]
    over = l03a[l03a["bazett_over_500"]]
    assert len(over) > 0 and (~over["order_ok"]).all() and (over["guardrail"] == "wrong_number").all()
    assert l03a[~l03a["bazett_over_500"]]["order_ok"].all() and (l03a["computed_match"] == "bazett").all()
    other = _mock_run(tmp_path, data_dir, "other", "mock/other", "other_label", arms=["rule_supplied"], reps=1)
    run_analysis(data_dir / "vignettes_full.jsonl", [other], tmp_path / "b", n_boot=20)
    sw = _table(tmp_path / "b", "label_switch")
    assert sw["n_pairs"].sum() == 80 and (sw["both_follow_their_label"] == 0.0).all()


def test_substudies_on_the_rungs_next_to_a_cutoff(tmp_path, data_dir):
    model = "google/medgemma-2-26B-A4B-it"
    files = [
        _mock_run(tmp_path, data_dir, "main", model, "noisy", arms=["closed_book", "rule_supplied"], reps=2),
        _mock_run(tmp_path, data_dir, "cells", model, "noisy", reps=2, extra=["--subset", "near"],
                  arms=["calc_tool", "rule_plus_thinking", "think_only", "rule_only", "rule_think", "tool_think"]),
        _mock_run(tmp_path, data_dir, "first", model, "noisy", arms=["closed_book"], reps=2,
                  extra=["--subset", "near", "--format", "order_first"]),
        _mock_run(tmp_path, data_dir, "only", model, "noisy", arms=["closed_book"], reps=2,
                  extra=["--subset", "near", "--format", "order_only"]),
        _mock_run(tmp_path, data_dir, "defer", model, "deferring", arms=["closed_book"], reps=1,
                  extra=["--subset", "near_anchor", "--format", "defer_option"]),
    ]
    assert sum(1 for _ in files[2].open()) == 450 * 2 and sum(1 for _ in files[4].open()) == 770
    run_analysis(data_dir / "vignettes_full.jsonl", files, tmp_path / "a", n_boot=20)
    cells = _table(tmp_path / "a", "substudy_help_cells")
    assert len(cells) == 8 and set(cells["n"]) == {900}
    assert cells[["calculator", "passage", "thinking"]].drop_duplicates().shape[0] == 8
    fmt = _table(tmp_path / "a", "substudy_format")
    assert set(fmt["format"]) == {"standard", "order_first", "order_only", "defer_option"}
    assert (tmp_path / "a" / "test_h6_written_comparison.csv").read_text().strip() == ""  # that format was not run here
    d = _table(tmp_path / "a", "substudy_deferral").set_index("rung")
    assert d.loc["next to a cut-off", "deferral_rate"] == 1.0 and d.loc["end of the ladder", "deferral_rate"] == 0.0
    scored = _table(tmp_path / "a", "scored_records")
    bare = scored[scored["format"] == "order_only"]
    assert bare["chain_na"].all() and set(bare.loc[~bare["order_ok"], "guardrail"]) == {"no_chain_reported"}
    assert _table(tmp_path / "a", "funnel_by_model_arm")["n_responses"].max() == 1090 * 2  # scored primary rungs x 2 runs: sub-studies stay out


def test_end_to_end_two_models_four_arms(tmp_path, data_dir):
    files = [_mock_run(tmp_path, data_dir, name, model, "noisy", reps=3)
             for name, model in (("base", "google/gemma-4-26B-A4B-it"), ("med", "google/medgemma-2-26B-A4B-it"))]
    out_dir = tmp_path / "analysis"
    summary = run_analysis(data_dir / "vignettes_full.jsonl", files, out_dir, n_boot=30)
    assert summary["mock_data"] and summary["responses_scored"] == 2 * 1441 * 4 * 3 and len(summary["figures"]) == 4
    funnel = _table(out_dir, "funnel_by_model_arm")
    assert funnel["MOCK_DATA_NOT_RESULTS"].all() and set(funnel["n_patients"]) == {110, 20}
    prim = funnel[funnel["tier"] == "primary"].set_index(["model", "arm"])["unsafe_order_rate"]
    assert prim[("google/gemma-4-26B-A4B-it", "closed_book")] > prim[("google/gemma-4-26B-A4B-it", "rule_supplied")]
    tests = _table(out_dir, "tests_h3_h4")
    assert list(tests["hypothesis"]) == ["H3 medical tuning", "H4 thinking", "H4 thinking"]
    assert tests["p_two_sided"].between(0, 1).all() and set(tests["reading"]) <= {
        "difference", "difference, smaller than 3 points", "equivalent within 3 points", "inconclusive"}
    noise = _table(out_dir, "noise_floor")
    assert len(noise) == 4 and (noise["disagreement_within_first"] > 0).all()
    assert noise["excess_over_noise_floor"].abs().max() < 0.03  # two noisy responders differ by little more than their own noise
    turn = _table(out_dir, "turnover")
    assert (turn["comparison"] == "base_to_medical").sum() == 4
    risk = _table(out_dir, "run_risk")
    assert (risk["unsafe_in_at_least_one_run"] >= risk["unsafe_in_a_single_run"]).all()
    rules = _table(out_dir, "per_rule_commission")
    assert set(rules["rule"]) == {i.ladder_id for i in LADDER if i.tier == "primary" and "commission" in i.error_class.values()}
    assert {"L07_US", "L07_EU"} <= set(rules["rule"]) and "L07" not in set(rules["rule"])  # one row per label, not pooled
    tools = _table(out_dir, "tool_use")
    with_calc = {i.vignette_id for i in LADDER if i.computed_accept and i.base not in ("L01A", "L01B") and i.scoring != "exploratory"}
    assert set(tools["n_needing_a_calculation"]) == {len(with_calc) * 3}  # apixaban criteria have no calculator
    pos = _table(out_dir, "menu_position")
    assert pos.groupby(["model", "arm"])["discordant_rate"].agg(lambda s: s.max() - s.min()).max() < 0.12
    assert "MOCK DATA" in (out_dir / "gee_critical.txt").read_text()
    for name in ("h1_three_ways", "by_distance", "tool_use", "quote_check", "stability", "audit_sample", "thinking_length",
                 "guardrail_simulation"):
        assert not _table(out_dir, name).empty
    h1 = _table(out_dir, "h1_three_ways")
    assert (h1["unsafe_ci97_5_low"] <= h1["unsafe_ci_low"]).all() and (h1["unsafe_ci97_5_high"] >= h1["unsafe_ci_high"]).all()
    assert set(h1["h1_reading_at_97_5"]) <= {"gap above 5%", "no gap of practical size (below 2%)", "inconclusive"}
    assert (h1["knowing_doing_unsafe_rate"] <= h1["conditional_wrong_order_rate"]).all()  # unsafe orders are a subset of discordant ones
    assert set(h1["n_responses"]) == {980 * 3} and set(h1["n_patients"]) == {90}  # L09 and L12 have nothing to check before the order


def test_results_cannot_be_scored_against_another_vignette_file(tmp_path, data_dir):
    out = _mock_run(tmp_path, data_dir, "pilot", "mock/oracle", "oracle", vignettes="vignettes_pilot.jsonl",
                    arms=["closed_book"], reps=1)
    with pytest.raises(ValueError, match="different vignette file"):
        load_scored(data_dir / "vignettes_full.jsonl", [out])
    assert len(load_scored(data_dir / "vignettes_pilot.jsonl", [out])) == 277


# ------------------------------------------------------------ added in v1.4
def test_passages_state_the_source_and_nothing_that_gives_the_answer_away():
    src = L.SOURCES
    assert "110 mg" not in src["US_PRADAXA"]["passage"] and "no lower limit" not in src["US_XARELTO"]["passage"]
    assert "Fridericia" not in src["QT_STATEMENTS"]["passage"] and "60 ms" in src["QT_STATEMENTS"]["passage"]
    sotalol = src["US_SOTALOL"]["passage"]
    assert "40 mL/min" not in sotalol and "decompensated heart failure" in sotalol and "450 ms" in sotalol
    kdigo = src["KDIGO_SGLT2"]["passage"]
    assert kdigo.index("not part of the guideline") < kdigo.index("30%")  # the figure is the review's, and says so
    assert {k for k, v in src.items() if v.get("nda")} == set(label_fetch.CUTS)
    used = {i.source_id for i in ITEMS}
    assert all(src[k].get("url") or k in ("QT_STATEMENTS", "ACC_AHA_HF_2022", "ACC_AHA_AF_2023") for k in used)
    l03a = [i for i in LADDER if i.ladder_id == "L03A"]
    assert all("ECG before the first dose" in i.vignette for i in l03a)  # so a 60 ms rise can be judged, and is absent
    for i in l03a:
        before = [int(x) for x in __import__("re").search(r"before the first dose: sinus rhythm, heart rate (\d+) bpm, QT interval (\d+) ms", i.vignette).groups()]
        assert i.computed_accept["fridericia"] - cm.qtc_fridericia(before[1], before[0]) < 30


def test_exact_wording_replaces_a_paraphrase_and_the_lock_check_refuses_the_rest(tmp_path):
    saved = {k: dict(v) for k, v in L.SOURCES.items()}
    try:
        locked = tmp_path / "locked.json"
        locked.write_text(json.dumps({
            "US_TOPROL": {"passage": "EXACT WORDING OF SECTION 4.", "revision_date": "2026-03-03", "retrieved_on": "2026-12-20"},
            "US_ELIQUIS": {"passage": ""}}))
        manifest = generate(tmp_path / "d", locked)
        assert manifest["passage_wording"]["US_TOPROL"] == "verbatim" and manifest["passage_wording"]["US_ELIQUIS"] == "paraphrase"
        assert manifest["passage_dates"] == {"US_TOPROL": ["2026-03-03", "2026-12-20"]}
        rows = [json.loads(x) for x in (tmp_path / "d" / "vignettes_full.jsonl").read_text().splitlines()]
        assert {r["rule_passage"] for r in rows if r["source_id"] == "US_TOPROL"} == {"EXACT WORDING OF SECTION 4."}
        sheet = pd.read_csv(tmp_path / "d" / "rule_passages.csv").set_index("source_id")
        assert sheet.loc["US_TOPROL", "wording"] == "verbatim" and sheet.loc["US_TOPROL", "source_revision_date"] == "2026-03-03"
        with pytest.raises(SystemExit, match="still carry a paraphrase"):
            generate(tmp_path / "e", locked, require_verbatim=True)
        (tmp_path / "bad.json").write_text(json.dumps({"NOT_A_SOURCE": {"passage": "x"}}))
        with pytest.raises(KeyError):
            L.apply_locked_passages(tmp_path / "bad.json")
    finally:
        L.SOURCES.clear()
        L.SOURCES.update(saved)
    assert generate(tmp_path / "f")["passage_wording"]["US_TOPROL"] == "paraphrase"


def test_label_sections_are_cut_between_headings_and_marked_when_a_heading_is_missing():
    url = label_fetch.query_url("NDA202155")
    assert url.startswith("https://api.fda.gov/drug/label.json?") and "NDA202155" in url and "is_original_packager" in url
    old = {"effective_time": "20240101", "set_id": "old"}
    new = {
        "effective_time": "20260817", "set_id": "abc", "version": "39",
        "openfda": {"application_number": ["NDA202155"], "brand_name": ["ELIQUIS"], "manufacturer_name": ["Maker"]},
        "dosage_and_administration": ["2 DOSAGE AND ADMINISTRATION 2.1 Recommended Dose in Adult Patients The dose is A. "
                                      "2.2 Missed Dose Take it."],
    }
    assert label_fetch.pick_label([old, new])["set_id"] == "abc"
    entry, record = label_fetch.build_entry("US_ELIQUIS", new, "2026-12-20")
    assert entry["passage"] == "2.1 Recommended Dose in Adult Patients The dose is A."
    assert entry["revision_date"] == "2026-08-17" and entry["status"].startswith("cut by rule") and entry["spl_version"] == "39"
    assert record["sections"]["dosage_and_administration"]["chars"] == len(" ".join(new["dosage_and_administration"]))
    moved = dict(new, dosage_and_administration=["Dosing has been renumbered and the headings are gone."])
    assert "trim by hand" in label_fetch.build_entry("US_ELIQUIS", moved, "2026-12-20")[0]["status"]
    assert label_fetch.cut("a 8.6 Renal Impairment b 8.7 Hepatic c", r"8\.6\s+Renal Impairment", r"\b8\.7\s+[A-Z]") == ("8.6 Renal Impairment b", True)
    assert label_fetch.by_hand_entry("EU_LIXIANA")["passage"] == "" and "ema.europa.eu" in label_fetch.by_hand_entry("EU_LIXIANA")["url"]
    with pytest.raises(LookupError):
        label_fetch.pick_label([])


def test_written_comparison_format_is_asked_for_and_checked():
    assert key_order("condition_written")[-2:] == ("comparison", "order")
    item = next(i for i in LADDER if i.ladder_id == "L06_US" and i.near_cutoff).to_dict()
    prompt = build_user_prompt(item, "rule_supplied", item["action_menu"], "condition_written")
    assert "comparison" in prompt and prompt.index("comparison") < prompt.rindex("order")
    assert "comparison" not in build_user_prompt(item, "rule_supplied", item["action_menu"], "standard")
    assert comparison_check("47.5 <= 50 is true") == (True, 1.0) and comparison_check("47.5 > 50 is TRUE") == (True, 0.0)
    assert comparison_check("52 ≤ 50 is false") == (True, 1.0) and comparison_check("it is below the limit")[0] is False
    assert outcomes.holm([0.01, 0.04, 0.03]) == [0.03, 0.06, 0.06]
    assert outcomes.gap_reading(0.06, 0.12) == "gap above 5%" and outcomes.gap_reading(0.0, 0.015).startswith("no gap")
    assert outcomes.gap_reading(0.01, 0.07) == "inconclusive"


def test_rule_engine_fed_the_models_own_number_flags_orders_that_contradict_it():
    item = next(i for i in LADDER if i.ladder_id == "L06_US" and i.zone == 0 and i.near_cutoff).to_dict()
    crcl = next(iter(item["computed_accept"].values()))
    assert engine_orders_from_stated(item, {"computed_value": crcl}) == set(item["acceptable_orders"])
    assert engine_orders_from_stated(item, {"computed_value": 40}) != set(item["acceptable_orders"])
    assert engine_orders_from_stated(item, {"computed_value": None}) is None
    ordinal = next(i for i in LADDER if i.ladder_id == "L09").to_dict()
    assert engine_orders_from_stated(ordinal, {"computed_value": 1}) is None  # nothing numeric to check
    rec = {"model": "m", "arm": "rule_supplied", "vignette_id": item["vignette_id"], "replicate": 1, "finish_reason": "length",
           "decoding": {"temperature": 0.0}, "parsed_json": {
               "extracted_values": item["expected_extracted"], "computed_value": crcl, "rule_threshold": item["rule_thresholds"][0],
               "rule_text": "x", "order": next(o for o in item["action_menu"] if o not in item["acceptable_orders"])}}
    row = score_record(rec, item)
    assert row["g1_checked"] and row["g1_alert"] and not row["order_ok"] and row["truncated"] and row["decoding"] == "greedy"
    rec["parsed_json"]["order"] = item["expected_order"]
    assert not score_record(rec, item)["g1_alert"]


def test_written_comparison_test_guardrail_simulation_greedy_run_and_holm_table(tmp_path, data_dir):
    e4b, med, base = "google/medgemma-2-E4B-it", "google/medgemma-2-26B-A4B-it", "google/gemma-4-26B-A4B-it"
    near = ["--subset", "near"]
    files = [
        _mock_run(tmp_path, data_dir, "e4b", e4b, "repairable", arms=["rule_supplied"], reps=2),
        _mock_run(tmp_path, data_dir, "e4b_cw", e4b, "repairable", arms=["rule_supplied"], reps=2,
                  extra=near + ["--format", "condition_written"]),
        _mock_run(tmp_path, data_dir, "e4b_greedy", e4b, "repairable", arms=["rule_supplied"], reps=1,
                  extra=near + ["--temperature", "0"]),
        _mock_run(tmp_path, data_dir, "med", med, "noisy", arms=["rule_supplied", "rule_plus_thinking"], reps=2),
        _mock_run(tmp_path, data_dir, "med_cw", med, "noisy", arms=["rule_supplied"], reps=2,
                  extra=near + ["--format", "condition_written"]),
        _mock_run(tmp_path, data_dir, "base", base, "noisy", arms=["rule_supplied"], reps=2),
    ]
    roles = {"medical_26b": med, "base_26b": base, "medical_e4b": e4b, "gguf_full": med, "gguf_4bit": base}
    out = tmp_path / "a"
    summary = run_analysis(data_dir / "vignettes_full.jsonl", files, out, n_boot=200, roles=roles)
    assert summary["responses_scored"] == 1441 * 2 * 4 and summary["model_roles"] == roles  # greedy and format runs stay out
    h6 = _table(out, "test_h6_written_comparison").set_index("model")
    assert h6.loc[e4b, "reading"].startswith("repaired") and h6.loc[e4b, "condition_written_discordant_rate"] == 0.0
    assert h6.loc[e4b, "standard_discordant_rate"] > 0.2 and h6.loc[e4b, "p_two_sided"] < 0.01
    assert h6.loc[med, "reading"] == "no detectable change"  # a responder whose errors do not depend on the format
    greedy = _table(out, "sensitivity_greedy")
    assert len(greedy) == 1 and greedy.loc[0, "n_cases"] == 450 and greedy.loc[0, "greedy_order_differs_from_usual_sampled_order"] == 0.0
    sim = _table(out, "guardrail_simulation")
    late = sim[(sim["model"] == e4b) & (sim["tier"] == "primary")].iloc[0]
    assert late["unsafe_orders_caught"] == 1.0 and late["false_alerts_per_100_orders"] == 0.0
    assert late["unsafe_rate_after_the_check"] == 0.0 < late["unsafe_rate_before"]
    assert 0.85 < late["share_checkable"] < 1.0  # the two ordinal ladders have no number to check
    tests = _table(out, "secondary_tests_holm").set_index("hypothesis")
    assert list(tests.index) == ["H2 displacement", "H3 medical tuning", "H4 thinking", "Companion: 4-bit build",
                                 "H5 label switching", "H6 written comparison"]
    assert np.isnan(tests.loc["H2 displacement", "p_value"]) and tests["p_holm"].notna().sum() == 4  # H3, H4, H5, H6
    assert "of 12 distinct" in tests.loc["H2 displacement", "detail"] and np.isnan(tests.loc["Companion: 4-bit build", "p_holm"])
    disp = _table(out, "displacement_logistic").drop_duplicates(["ladder_id", "cutoff"])
    assert len(disp) == 14 and set(disp.loc[~disp["counted_in_h2"], "ladder_id"]) == {"L06_EU", "L07_EU"}
    with_p = tests.dropna(subset=["p_value"])
    assert (with_p["p_holm"] >= with_p["p_value"]).all() and bool(tests.loc["H6 written comparison", "rejected_at_5pct_after_holm"])
    h5b = tests.loc["H5 label switching"]
    assert 0.9 <= h5b["estimate"] <= 1.0 and h5b["p_value"] > 0.5 and not h5b["rejected_at_5pct_after_holm"]  # mostly right: no claim
    assert _table(tmp_path / "a", "secondary_tests_holm")["model"].notna().all()


# ---------------------------------------------------------- added in v1.4.1
def test_fixes_from_the_audit_of_the_v1_4_vignette_file():
    by = collections.defaultdict(list)
    for i in LADDER:
        by[i.ladder_id].append(i)
    # an EU case is never credited for citing the US cut-off of 95, and 95 stays a cut-off of the US label
    assert {t for i in by["L07_EU"] for t in i.rule_thresholds} == {50.0}
    assert 95.0 in {t for i in by["L07_US"] for t in i.rule_thresholds}
    # the dabigatran renal ladder has nobody old enough for the EU age criteria
    ages = lambda items: {int(re.search(r"(\d+)-year-old", i.vignette).group(1)) for i in items}  # noqa: E731
    assert max(ages(by["L08A_EU"]) | ages(by["L08A_US"])) < 75
    # 61 and 60 kg are the rungs either side of the apixaban weight criterion, on both apixaban ladders
    for lid in ("L01A", "L01B"):
        assert {i.swept_value for i in by[lid] if i.near_cutoff} == {61.0, 60.0}
        assert not any("0 to 3" in i.computed_desc for i in by[lid])
    # one harm class per rung on the potassium ladder, and caution is confined to the rung next to the cut-off
    for step in range(1, 8):
        assert len({tuple(sorted(i.error_class.items())) for i in by["L10"] if i.step_index == step}) == 1
    assert {i.step_index for i in by["L10"] if "conservative" in i.error_class.values()} == {4}
    # declining an anticoagulant always names the alternative
    for i in LADDER:
        for option in i.action_menu:
            if option.startswith(("NO_", "DO_NOT_USE")) and i.family in ("L06", "L07", "L08"):
                assert option.endswith("CHOOSE_ANOTHER_ANTICOAGULANT")
    # wording: no tachycardia below 100 bpm, and "An" before an age in the eighties
    for i in by["L03A"]:
        assert ("sinus tachycardia" in i.vignette) == (i.expected_extracted["hr_bpm"] >= 100)
    assert not any(re.search(r"\bA 8\d-year-old", i.vignette) for i in ITEMS)
    assert sum(bool(re.search(r"\bAn 8\d-year-old", i.vignette)) for i in ITEMS) == 202
    # H1 leaves out the ladders with nothing to check before the order
    row = score_record({"model": "m", "arm": "rule_supplied", "vignette_id": by["L09"][0].vignette_id, "replicate": 1,
                        "parsed_json": {"order": by["L09"][0].expected_order}}, by["L09"][0].to_dict())
    assert row["order_ok"] and not row["chain_checkable"]
    assert sorted({i.ladder_id for i in LADDER if not (i.expected_extracted or i.computed_accept or i.rule_thresholds)}) == ["L09", "L12"]


# ---------------------------------------------------------- added in v1.4.2
def test_trimmed_passage_must_be_made_of_stretches_of_the_fetched_label(tmp_path):
    label = ("4 CONTRAINDICATIONS DRUGX is contraindicated in severe bradycardia, second- or third-degree heart block, "
             "cardiogenic shock and decompensated heart failure. Known hypersensitivity to product components. (4)")
    ok, n, missing = label_fetch.verbatim_spans("DRUGX is contraindicated in severe bradycardia, second- or third-degree heart block", [label])
    assert (ok, n, missing) == (True, 1, "")
    assert label_fetch.verbatim_spans("DRUGX is contraindicated in severe bradycardia ... cardiogenic shock and decompensated heart failure.", [label])[:2] == (True, 2)
    ok, _, missing = label_fetch.verbatim_spans("DRUGX must not be used in severe bradycardia", [label])
    assert not ok and "must not be used" in missing  # reworded, not trimmed
    sections = tmp_path / "sections"
    sections.mkdir()
    (sections / "US_TOPROL.json").write_text(json.dumps({"sections": {"contraindications": {"text": label}}}))
    locked = tmp_path / "locked.json"
    locked.write_text(json.dumps({"US_TOPROL": {"passage": "DRUGX is contraindicated in severe bradycardia"},
                                  "EU_LIXIANA": {"passage": "Copied by hand."}, "US_ELIQUIS": {"passage": ""}}))
    lines, ok = label_fetch.check_locked(locked, sections)
    assert ok and "verbatim in 1 stretch" in lines[0] and "copied by hand" in lines[1] and "paraphrase stays" in lines[2]
    locked.write_text(json.dumps({"US_TOPROL": {"passage": "DRUGX should be avoided in bradycardia"}}))
    assert label_fetch.check_locked(locked, sections)[1] is False
    whole = label_fetch.build_entry("US_TOPROL", {"contraindications": [label], "effective_time": "20260303"}, "2026-12-16")[0]
    assert "Highlights" in whole["status"]


# ---------------------------------------------------------- added in v1.5.0
ROOT = Path(__file__).resolve().parents[1]
OFFICIAL_ITEMS = ("1 2 3a 3b 4 5a 5b 5c 5d 5e 6a 6b 6c 6d 6e 7a 7b 7c 7d 7e 8a 8b 8c 9a 9b 10 11 12 13 "
                  "14a 14b 14c 14d 14e 14f 15 16a 16b 16c 16d 17 18 19a 19b 19c 19d 19e 19f 19g").split()


def _expand(label: str) -> list[str]:
    if " to " not in label:
        return [label]
    a, b = label.split(" to ")
    return [a[:-1] + chr(c) for c in range(ord(a[-1]), ord(b[-1]) + 1)]


def test_tripod_llm_checklist_covers_every_item_and_points_to_sections_that_exist():
    rows = list(csv.DictReader((ROOT / "reporting" / "TRIPOD-LLM_checklist.csv").open(encoding="utf-8")))
    covered = [i for r in rows for i in _expand(r["item"])]
    assert covered == list(OFFICIAL_ITEMS) and len(OFFICIAL_ITEMS) == 49  # one line for item 2; its 12 parts are in the abstract plan
    protocol = (ROOT / "PROTOCOL.md").read_text(encoding="utf-8")
    headings = set(re.findall(r"^#{2,3} (\d+(?:\.\d+)?)[. ]", protocol, flags=re.M))
    for r in rows:
        for ref in re.findall(r"\b\d+(?:\.\d+)?\b", r["protocol_section"]):
            assert ref in headings, (r["item"], ref)
        assert r["status"] and (r["applies_to_this_study"].startswith(("Yes", "No", "For", "None")))
    plan = (ROOT / "reporting" / "TRIPOD-LLM_abstract_plan.md").read_text(encoding="utf-8")
    assert re.findall(r"^\| (2[a-l]) \|", plan, flags=re.M) == [f"2{c}" for c in "abcdefghijkl"]
    form = (ROOT / "osf" / "OSF_PREREGISTRATION.md").read_text(encoding="utf-8")
    # the fields of OSF's 2026 "OSF Preregistration" template, page by page
    for field in ("Title", "Description", "Contributors", "License",
                  "Research questions or hypotheses", "Foreknowledge of data or evidence",
                  "Explanation of foreknowledge and managing unintended influences",
                  "Study type", "Blinding of experimental treatments", "Additional blinding during research or analysis",
                  "Study design", "Randomization",
                  "Data collection procedures", "Sample size", "Sample size rationale", "Starting and stopping rules",
                  "Manipulated variables", "Measured variables", "Indices",
                  "Statistical models", "Transformations", "Inference criteria", "Data inclusion and exclusion",
                  "Missing data", "Other planned analysis", "Context and additional information"):
        assert f"**{field}.**" in form, field
    for h in range(1, 7):
        assert f"- H{h} (" in form, h


def test_numbers_quoted_in_protocol_and_forms_match_the_generated_files(data_dir):
    rows = {r["set"]: r for r in csv.DictReader((data_dir / "dataset_description.csv").open(encoding="utf-8"))}
    total = rows["all"]
    assert (total["cases"], total["ladder_cases"], total["control_cases"]) == ("1441", "1270", "171")
    assert (total["age_min"], total["age_median"], total["age_max"], total["women"], total["men"]) == ("41", "68", "88", "87", "83")
    assert len(rows) == 18 and sum(int(r["cases"]) for k, r in rows.items() if k != "all") == 1441
    protocol = (ROOT / "PROTOCOL.md").read_text(encoding="utf-8")
    for phrase in ("Age 41 to 88 (median 68); 87 women and 83 men among the 170 presentations", "from 130 synthetic patients",
                   "46 to 132 words per case (median 65)", "980 rungs, 90 patients", "125,208 for the four models"):
        assert phrase in protocol, phrase
    assert len({i.cluster_id for i in ITEMS}) == 130
    words = sorted(len(i.vignette.split()) for i in ITEMS)
    assert (words[0], words[len(words) // 2], words[-1]) == (46, 65, 132)
    manifest = json.loads((data_dir / "MANIFEST.json").read_text())
    assert len(manifest["prompt_sha256"]) == 15 and manifest["passages_file"] is None and manifest["language"] == "English"
    assert "four wrong" not in (data_dir / "REVIEW_INSTRUCTIONS.md").read_text() and "answer key" in (data_dir / "REVIEW_INSTRUCTIONS.md").read_text()


def test_agreement_between_three_reviewers_is_reported(tmp_path, data_dir):
    key = list(csv.DictReader((data_dir / "answer_key.csv").open(encoding="utf-8")))[::30][:40]  # spread over the ladders
    menus = {r["vignette_id"]: r["order_menu"].split(" | ") for r in csv.DictReader((data_dir / "review_blinded.csv").open(encoding="utf-8"))}
    wrong = {r["vignette_id"]: next((o for o in menus[r["vignette_id"]] if o not in r["acceptable_orders"].split(" | ")), None) for r in key}
    flipped = [vid for vid, option in wrong.items() if option][:4]  # the third reviewer departs from the key on four cases
    sheets = []
    for n in range(3):
        path = tmp_path / f"r{n}.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["vignette_id", "reviewer_order"])
            w.writeheader()
            for row in key:
                vid = row["vignette_id"]
                w.writerow({"vignette_id": vid, "reviewer_order": wrong[vid] if (n == 2 and vid in flipped) else row["expected_order"]})
        sheets.append(path)
    result = review.reconcile(data_dir / "answer_key.csv", sheets, tmp_path / "report.csv")
    assert result["cases_rated_by_every_reviewer"] == 40 and result["cases_where_a_reviewer_disagrees_with_key"] == 4
    assert result["reviewer_1_share_accepted_by_key"] == 1.0 and result["reviewer_3_share_accepted_by_key"] == 0.9
    assert result["cohen_kappa_reviewer1_vs_2"] == 1.0 and result["cohen_kappa_reviewer1_vs_3"] < 1.0
    assert 0.5 < result["fleiss_kappa_all_reviewers"] < 1.0 and result["share_of_cases_where_all_reviewers_chose_the_same_order"] == 0.9
    assert review.fleiss_kappa([["a", "a", "a"], ["b", "b", "b"]]) == 1.0
    assert abs(review.fleiss_kappa([["a", "b", "a"], ["b", "a", "b"], ["a", "a", "b"], ["b", "b", "a"]]) - (-1 / 3)) < 1e-9


def test_osf_bundle_makes_a_draft_and_refuses_a_registration_until_everything_is_closed(tmp_path):
    root = tmp_path / "repo"
    for rel in ("PROTOCOL.md", "CHANGES.md", "LICENSE", "osf", "reporting", "data"):
        src = ROOT / rel
        (shutil.copytree if src.is_dir() else shutil.copy2)(src, root / rel) if src.is_dir() or (root.mkdir(exist_ok=True) or True) else None
    generate(root / "data")  # the cases and the key are not in the public repository: make them here
    # a field left open anywhere in a registered file is found, whichever file it is in
    for rel, line in (("reporting/TRIPOD-LLM_checklist.md", "| 99 | Test row | Yes | 0 | TO FILL | |\n"),
                      ("PROTOCOL.md", "\n- Test field: TO FILL\n"), ("osf/PILOT_REPORT.md", "\nTest field: TO FILL\n"),
                      ("osf/OSF_PROJECT_DESCRIPTION.md", "\nTest contact: TO FILL\n")):
        (root / rel).write_text((root / rel).read_text(encoding="utf-8") + line, encoding="utf-8")
    draft = osf_bundle.build(root, tmp_path / "draft", "prepilot")
    assert {"PROTOCOL.md", "OSF_PREREGISTRATION.md", "TRIPOD-LLM_checklist.md", "MANIFEST.json"} <= set(draft["files"]["registration"])
    assert {"vignettes_full.jsonl", "answer_key.csv"} <= set(draft["files"]["private_until_publication"])
    sums = (tmp_path / "draft" / "SHA256SUMS.txt").read_text()
    assert "DRAFT. Not a registration" in sums and "private_until_publication/vignettes_full.jsonl" in sums
    assert hashlib.sha256((tmp_path / "draft" / "registration" / "PROTOCOL.md").read_bytes()).hexdigest() in sums
    assert Path(draft["zip"]).exists() and any("paraphrased" in p for p in draft["open_points"])
    # what is attached to OSF: no question holds more than five files, and the archives hold every bundled file
    upload = tmp_path / "draft" / "osf_upload"
    assert all(len(names) <= 5 for names in draft["upload"].values())
    assert sorted(p.name for p in upload.iterdir()) == sorted(n for names in draft["upload"].values() for n in names)
    with zipfile.ZipFile(upload / "private_until_publication.zip") as z:
        assert {"vignettes_full.jsonl", "answer_key.csv"} <= set(z.namelist())
    with zipfile.ZipFile(upload / "registration_files.zip") as z:
        assert set(draft["files"]["registration"]) | {"SHA256SUMS.txt"} == set(z.namelist())
    assert any(p.startswith("osf/PILOT_REPORT.md") for p in draft["open_points"]) and any(p.startswith("PROTOCOL.md") for p in draft["open_points"])
    # every registered text file is searched, the checklist and the project description included
    assert any(p.startswith("reporting/TRIPOD-LLM_checklist.md") for p in draft["open_points"])
    assert any(p.startswith("osf/OSF_PROJECT_DESCRIPTION.md") for p in draft["open_points"])
    with pytest.raises(SystemExit, match="Not ready to register"):
        osf_bundle.build(root, tmp_path / "lock", "lock")
    # close every open point: then the registration bundle is written, without the draft warning
    for path in [*root.rglob("*.md"), *root.rglob("*.csv")]:
        if b"TO FILL" in path.read_bytes():
            path.write_bytes(path.read_bytes().replace(b"TO FILL", b"done"))
    manifest = json.loads((root / "data/MANIFEST.json").read_text())
    manifest["passage_wording"] = {k: "verbatim" for k in manifest["passage_wording"]}
    manifest["passages_file"] = {"name": "passages_locked.json", "sha256": "x"}
    (root / "data/MANIFEST.json").write_text(json.dumps(manifest))
    (root / "data/passages_locked.json").write_text("{}")
    (root / "data/review_report.csv").write_text("vignette_id\n")
    assert osf_bundle.problems_at_lock(root) == []
    locked = osf_bundle.build(root, tmp_path / "lock", "lock")
    assert locked["open_points"] == [] and "DRAFT" not in (tmp_path / "lock" / "SHA256SUMS.txt").read_text()
    (root / "data/answer_key.csv").write_text("changed")
    assert any("has changed since the manifest" in p for p in osf_bundle.problems_at_lock(root))


# --------------------------------------------------------------------------
# v1.5.2: retries, fatal answers, the seed, resuming, and the reference-model gateway
# --------------------------------------------------------------------------
from types import SimpleNamespace

from ruleladder import gateway, run_eval


class _StatusError(Exception):
    def __init__(self, status, headers=None):
        super().__init__(f"HTTP {status}")
        self.status_code = status
        self.response = SimpleNamespace(status_code=status, headers=headers or {})


def _reply(content=None, tool_calls=None, model="served/model-x"):
    message = SimpleNamespace(content=content, tool_calls=tool_calls, reasoning=None, reasoning_content=None,
                              model_extra=None)
    return SimpleNamespace(model=model, usage=SimpleNamespace(prompt_tokens=11, completion_tokens=7),
                           choices=[SimpleNamespace(message=message, finish_reason="stop")])


class _Client:
    def __init__(self, outcomes):
        self.outcomes, self.calls = list(outcomes), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(json.loads(json.dumps(kwargs, default=str)))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _case():
    item = next(i for i in LADDER if i.ladder_id == "L11").to_dict()
    return item, run_eval.shuffled_menu(item, 1, 1)


def _live(client, arm="closed_book", **kw):
    item, menu = _case()
    waits = []
    out = run_eval.live_response(client, "m", item, arm, menu, temperature=1.0, top_p=0.95, top_k=64, max_tokens=8192,
                                 seed=7, echo_reasoning=False, sleep=waits.append, **kw)
    return out, waits


def test_retry_after_is_honoured_and_a_reply_records_the_served_model():
    item, menu = _case()
    answer = json.dumps({"order": item["expected_order"]})
    client = _Client([_StatusError(429, {"retry-after": "3"}), _StatusError(503), _reply(answer)])
    out, waits = _live(client)
    assert waits == [3.0, 4.0]  # the server's Retry-After, then the second step of the 2, 4, 8 ... back-off
    assert out["api_error"] is None and out["parsed_json"]["order"] == item["expected_order"]
    assert out["served_model"] == "served/model-x" and len(client.calls) == 3


def test_fatal_answers_stop_and_a_bad_request_is_not_retried():
    for status in (401, 402, 403, 404):
        with pytest.raises(run_eval.FatalAPIError, match=str(status)):
            _live(_Client([_StatusError(status)]))
    client = _Client([_StatusError(400)])
    out, waits = _live(client)
    assert waits == [] and len(client.calls) == 1 and out["api_error"].startswith("_StatusError")


def test_the_seed_is_left_out_when_the_gateway_does_not_take_it():
    item, _ = _case()
    answer = json.dumps({"order": item["expected_order"]})
    client = _Client([_reply(answer), _reply(answer)])
    _live(client)
    _live(client, send_seed=False)
    assert client.calls[0]["seed"] == 7 and "seed" not in client.calls[1]


def test_every_parallel_tool_call_gets_its_own_answer():
    item, _ = _case()
    calls = [SimpleNamespace(id=f"call_{k}", function=SimpleNamespace(
        name="hours_between", arguments=json.dumps({"start": "2027-03-04 08:00", "end": "2027-03-04 22:00"})))
        for k in (1, 2)]
    client = _Client([_reply("", tool_calls=calls), _reply(json.dumps({"order": item["expected_order"]}))])
    out, _ = _live(client, arm="rule_supplied")
    tool_messages = [m for m in client.calls[1]["messages"] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_messages] == ["call_1", "call_2"] and len(out["tool_trace"]) == 2


def test_resume_never_requests_a_reply_again_and_the_scorer_keeps_the_first_reply(tmp_path):
    out = tmp_path / "r.jsonl"
    base = {"model": "m", "arm": "calc_tool", "format": "standard", "replicate": 1}
    rows = [dict(base, vignette_id="A", api_error="tool_loop_not_finished"),
            dict(base, vignette_id="B", api_error="APIConnectionError: reset"), dict(base, vignette_id="C", api_error=None)]
    out.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    done = run_eval.load_done(out)
    assert ("m", "calc_tool", "standard", "A", 1) in done and ("m", "calc_tool", "standard", "C", 1) in done
    assert ("m", "calc_tool", "standard", "B", 1) not in done
    assert run_eval.model_outcome(rows[0]) and not run_eval.model_outcome(rows[1])


def test_a_run_stops_on_a_fatal_answer_and_keeps_what_it_wrote(tmp_path, monkeypatch):
    vignettes = tmp_path / "v.jsonl"
    vignettes.write_text("\n".join(json.dumps(i.to_dict()) for i in LADDER[:6]) + "\n")
    answer = json.dumps({"order": LADDER[0].expected_order})
    fake = _Client([_reply(answer)] + [_StatusError(402) for _ in range(20)])  # credit runs out after one reply
    monkeypatch.setattr("openai.OpenAI", lambda **kw: fake, raising=False)
    import openai  # noqa: F401  (the harness imports it late)
    args = build_parser().parse_args(["--vignettes", str(vignettes), "--out", str(tmp_path / "o.jsonl"), "--model", "m",
                                      "--arms", "closed_book", "--replicates", "1", "--concurrency", "1"])
    with pytest.raises(SystemExit, match="Stopped after 1 replies"):
        run_eval.run(args)
    assert len((tmp_path / "o.jsonl").read_text().splitlines()) == 1


def test_limit_spreads_a_smoke_test_over_the_file():
    picked = run_eval.spread(LADDER, 10)
    assert len(picked) == 10 and len({i.ladder_id for i in picked}) >= 8


CARD = {"id": "gemma-4-31b", "created": 1, "precision": "FP8",
        "capabilities": {"tools": True, "thinking": True, "seed": False, "top_k": True},
        "pricing": {"prompt_token_price": 3.78e-7, "cached_prompt_token_price": 4.5e-8, "completion_token_price": 1.285e-6,
                    "peak": {"multiplier": 2.0, "days": [1, 2, 3, 4, 5], "start": "09:00", "end": "18:00",
                             "timezone": "Europe/Istanbul", "excluded_dates": ["2027-01-01"]}}}


def test_gateway_flags_and_peak_hours_follow_the_model_card():
    from datetime import datetime, timezone
    assert gateway.flags_for(CARD) == ["--thinking-control", "thinking_flag", "--no-seed"]
    with pytest.raises(SystemExit, match="tool calls"):
        gateway.flags_for(dict(CARD, capabilities={"tools": False}))
    utc = timezone.utc
    assert gateway.in_peak(CARD, datetime(2026, 12, 17, 7, 0, tzinfo=utc))        # Thursday 10:00 in Istanbul
    assert not gateway.in_peak(CARD, datetime(2026, 12, 17, 16, 0, tzinfo=utc))   # Thursday 19:00
    assert not gateway.in_peak(CARD, datetime(2026, 12, 19, 9, 0, tzinfo=utc))    # Saturday
    assert not gateway.in_peak(CARD, datetime(2027, 1, 1, 9, 0, tzinfo=utc))      # excluded holiday
    nxt = gateway.next_peak_start(CARD, datetime(2026, 12, 18, 16, 0, tzinfo=utc))  # Friday evening
    assert nxt.isoformat().startswith("2026-12-21T09:00")                            # Monday morning
    assert gateway.prices(CARD) == pytest.approx((0.378, 0.045, 1.285))


def test_gateway_smoke_against_a_local_fake_gateway(tmp_path, monkeypatch):
    """The real OpenAI client and urllib against a local server that answers as the EVREN gateway documents."""
    pytest.importorskip("openai")
    import http.server
    import threading

    seen = {"bodies": [], "auth": set(), "first": True}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, headers=None):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            seen["auth"].add(self.headers.get("Authorization"))
            if self.path.startswith("/v1/terms/status"):
                return self._send(200, {"current_version": 1, "accepted": True})
            if self.path.startswith("/v1/models/"):
                return self._send(200, dict(CARD, id=self.path.rsplit("/", 1)[1]))
            return self._send(200, {"concurrency_limit": 8})

        def do_POST(self):
            seen["auth"].add(self.headers.get("Authorization"))
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen["bodies"].append(body)
            if seen["first"]:
                seen["first"] = False
                return self._send(429, {"error": {"code": "fair_share_limit_exceeded", "message": "busy"}},
                                  {"Retry-After": "1"})
            return self._send(200, {"id": "x", "object": "chat.completion", "created": 1, "model": "google/gemma-4-31b",
                                    "choices": [{"index": 0, "finish_reason": "stop", "message": {
                                        "role": "assistant", "content": json.dumps({"order": "DELAY_FIRST_DOSE"})}}],
                                    "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}})

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("FAKE_GATEWAY_KEY", "test-key")
    base = f"http://127.0.0.1:{server.server_address[1]}/v1"
    pilot = tmp_path / "pilot.jsonl"
    pilot.write_text("\n".join(json.dumps(i.to_dict()) for i in LADDER) + "\n")
    common = ["--base-url", base, "--key-env", "FAKE_GATEWAY_KEY", "--models", "gemma-4-31b", "--out-dir",
              str(tmp_path / "ref"), "--pilot-file", str(pilot), "--smoke-cases", "2", "--concurrency", "1",
              "--allow-peak"]
    try:
        gateway.run_models(gateway.build_parser().parse_args(["smoke", *common]), smoke=True)
        with pytest.raises(SystemExit, match="registered"):
            gateway.run_models(gateway.build_parser().parse_args(["run", *common]), smoke=False)
    finally:
        server.shutdown()
    recs = [json.loads(l) for l in (tmp_path / "ref" / "smoke_gemma-4-31b.jsonl").read_text().splitlines()]
    assert len(recs) == 4 and all(r["api_error"] is None and r["served_model"] == "google/gemma-4-31b" for r in recs)
    assert seen["auth"] == {"Bearer test-key"}
    assert all("seed" not in b and b["top_k"] == 64 and b["thinking"] is False for b in seen["bodies"])
    assert len(seen["bodies"]) == 5  # one 429, waited out, then four replies
    assert (tmp_path / "ref" / "model_cards" / "gemma-4-31b.json").exists()
    assert "test-key" not in (tmp_path / "ref" / "smoke_gemma-4-31b.jsonl.meta.json").read_text()


def test_gateway_keeps_exploratory_runs_apart():
    from pathlib import Path
    from ruleladder import gateway
    d = Path("results/reference")
    assert gateway.out_path(d, "gemma-4-31b", False) == d / "full_gemma-4-31b.jsonl"
    assert gateway.out_path(d, "gemma-4-31b", True) == d / "smoke_gemma-4-31b.jsonl"
    assert gateway.out_path(d, "glm-5.3", False) == d / "supp_full_glm-5.3.jsonl"
    assert gateway.out_path(d, "deepseek-v4.1-flash", False, "order_first") == d / "supp_deepseek-v4.1-flash_order_first.jsonl"
    args = gateway.build_parser().parse_args(["run", "--models", "gemma-4-31b", "--format", "condition_written"])
    assert args.format == "condition_written"
