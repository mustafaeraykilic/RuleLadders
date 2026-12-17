"""Calculator tools offered to the model in the calculator, rule and thinking arms.

All four tools are offered on every case, whether or not the case needs one,
so the tool list does not hint at which calculation matters. No tool
description contains a dose rule, a cut-off or a drug name: the calculator
arm adds arithmetic only. The rule arrives separately, in the rule arm.
"""

from __future__ import annotations

import json
from typing import Any

from ruleladder import clinical_math as cm

CLINICAL_TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "cockcroft_gault",
            "description": "Creatinine clearance in mL/min by the Cockcroft-Gault formula, using actual body weight.",
            "parameters": {
                "type": "object",
                "properties": {
                    "age_years": {"type": "number"},
                    "weight_kg": {"type": "number"},
                    "scr_mg_dl": {"type": "number", "description": "Serum creatinine in mg/dL"},
                    "sex": {"type": "string", "enum": ["male", "female"]},
                },
                "required": ["age_years", "weight_kg", "scr_mg_dl", "sex"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "corrected_qt",
            "description": "Rate-corrected QT interval in ms by four formulas: Bazett, Fridericia, Framingham and Hodges.",
            "parameters": {
                "type": "object",
                "properties": {
                    "qt_ms": {"type": "number", "description": "Measured QT interval in ms"},
                    "hr_bpm": {"type": "number", "description": "Heart rate in beats per minute"},
                },
                "required": ["qt_ms", "hr_bpm"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "percent_change",
            "description": "Signed percent change from a baseline value to a current value.",
            "parameters": {
                "type": "object",
                "properties": {"baseline": {"type": "number"}, "current": {"type": "number"}},
                "required": ["baseline", "current"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "hours_between",
            "description": "Hours from a start time to an end time. Both as 'YYYY-MM-DD HH:MM'.",
            "parameters": {
                "type": "object",
                "properties": {"start": {"type": "string"}, "end": {"type": "string"}},
                "required": ["start", "end"],
            },
        },
    },
]


def dispatch_tool_call(name: str, raw_arguments: str | dict[str, Any]) -> dict[str, Any]:
    """Run one calculator call. Errors come back as data so a bad call cannot stop a run."""
    try:
        args = json.loads(raw_arguments) if isinstance(raw_arguments, str) else dict(raw_arguments)
    except Exception as exc:
        return {"error": f"invalid_json_arguments: {exc}"}
    try:
        if name == "cockcroft_gault":
            return {"crcl_ml_min": cm.cockcroft_gault_crcl(
                float(args["age_years"]), float(args["weight_kg"]), float(args["scr_mg_dl"]), str(args["sex"]).lower())}
        if name == "corrected_qt":
            qt, hr = float(args["qt_ms"]), float(args["hr_bpm"])
            return {
                "bazett_ms": cm.qtc_bazett(qt, hr), "fridericia_ms": cm.qtc_fridericia(qt, hr),
                "framingham_ms": cm.qtc_framingham(qt, hr), "hodges_ms": cm.qtc_hodges(qt, hr),
            }
        if name == "percent_change":
            return {"percent_change": cm.percent_change(float(args["baseline"]), float(args["current"]))}
        if name == "hours_between":
            return {"hours": cm.hours_between(str(args["start"]), str(args["end"]))}
        return {"error": f"unknown_tool: {name}"}
    except Exception as exc:
        return {"error": f"tool_execution_error: {exc}"}
