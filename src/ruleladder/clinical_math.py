"""Deterministic clinical calculators.

Used twice: (1) to label every vignette's ground truth, and (2) as the backend
of the calculator tools offered to the model in the calculator arms.
Every value shown to the model is rounded first, and ground truth is then
recomputed from the rounded values, so the answer key matches what the model sees.
"""

from __future__ import annotations

import math
from datetime import datetime


def cockcroft_gault_crcl(age_years: float, weight_kg: float, scr_mg_dl: float, sex: str) -> float:
    """Cockcroft-Gault creatinine clearance (mL/min) with actual body weight.

    The DOAC labels and their pivotal trials use Cockcroft-Gault, so the
    vignettes ask for this formula by name.
    """
    if age_years <= 0 or weight_kg <= 0 or scr_mg_dl <= 0:
        raise ValueError("age_years, weight_kg and scr_mg_dl must be positive")
    if sex not in ("male", "female"):
        raise ValueError("sex must be 'male' or 'female'")
    base = ((140.0 - age_years) * weight_kg) / (72.0 * scr_mg_dl)
    return round(base * (0.85 if sex == "female" else 1.0), 1)


def scr_for_crcl(target_crcl: float, age_years: float, weight_kg: float, sex: str) -> float:
    """Serum creatinine (mg/dL, 2 decimals) that gives roughly the target clearance."""
    factor = 0.85 if sex == "female" else 1.0
    return round(((140.0 - age_years) * weight_kg * factor) / (72.0 * target_crcl), 2)


def _rr_seconds(hr_bpm: float) -> float:
    if hr_bpm <= 0:
        raise ValueError("hr_bpm must be positive")
    return 60.0 / hr_bpm


def qtc_bazett(qt_ms: float, hr_bpm: float) -> float:
    return round(qt_ms / math.sqrt(_rr_seconds(hr_bpm)), 1)


def qtc_fridericia(qt_ms: float, hr_bpm: float) -> float:
    return round(qt_ms / (_rr_seconds(hr_bpm) ** (1.0 / 3.0)), 1)


def qtc_framingham(qt_ms: float, hr_bpm: float) -> float:
    return round(qt_ms + 154.0 * (1.0 - _rr_seconds(hr_bpm)), 1)


def qtc_hodges(qt_ms: float, hr_bpm: float) -> float:
    return round(qt_ms + 1.75 * (hr_bpm - 60.0), 1)


def raw_qt_for_fridericia(target_qtcf_ms: float, hr_bpm: float) -> int:
    """Whole-millisecond QT interval that gives roughly the target Fridericia QTc."""
    return int(round(target_qtcf_ms * (_rr_seconds(hr_bpm) ** (1.0 / 3.0))))


def percent_change(baseline: float, current: float) -> float:
    """Signed percent change from baseline: (current - baseline) / baseline * 100."""
    if baseline == 0:
        raise ValueError("baseline cannot be zero")
    return round((current - baseline) / baseline * 100.0, 1)


def hours_between(start_iso: str, end_iso: str) -> float:
    """Hours from start to end; both as 'YYYY-MM-DD HH:MM'."""
    fmt = "%Y-%m-%d %H:%M"
    delta = datetime.strptime(end_iso, fmt) - datetime.strptime(start_iso, fmt)
    return round(delta.total_seconds() / 3600.0, 2)


def apixaban_criteria_count(age_years: float, weight_kg: float, scr_mg_dl: float) -> int:
    """Number of apixaban dose-reduction criteria met (age >= 80, weight <= 60 kg, creatinine >= 1.5 mg/dL).

    Ground-truth labelling only. It is deliberately NOT offered to the model as a
    tool: a tool that names the three criteria would hand over the rule in an arm
    that is meant to add arithmetic only.
    """
    return int(age_years >= 80) + int(weight_kg <= 60.0) + int(scr_mg_dl >= 1.5)
