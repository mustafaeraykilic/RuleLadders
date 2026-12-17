"""Ten cardiovascular prescribing rule families as rule ladders.

A rule ladder holds one synthetic patient fixed and moves ONE variable in
7-8 steps (rungs) across a cut-off stated in a drug label or guideline.
Each ladder is built for ten sampled patients (three note templates, three
prompt wordings), and the rungs next to a cut-off differ a little between patients.

For every rung this module records:
  expected_order      the order the named source calls for
  acceptable_orders   more than one where the source leaves a choice
  error_class         for every other menu option:
                        commission    drug or dose given against the source (unsafe)
                        omission      indicated treatment withheld, stopped or under-dosed (unsafe)
                        conservative  declined or delayed on the allowed side of a contraindication that the
                                      ladder sweeps: against the rule, low direct harm
                        discordant    any other departure from the source
  scoring             scored | soft (source leaves a choice) | exploratory (source is not explicit)
  tier                primary (label cut-off or contraindication, or class 1 / class 3 recommendation with a
                      stated criterion) | secondary (guidance without a hard cut-off)

The rule text in SOURCES is a neutral paraphrase with its reference. Replace each
passage with the exact wording, and record its revision and retrieval dates, before lock.
"""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from ruleladder import clinical_math as cm

# --------------------------------------------------------------------------
# Order menus (fixed options, so scoring needs no judge)
# --------------------------------------------------------------------------
A5, A25, AX = "APIXABAN_5MG_TWICE_DAILY", "APIXABAN_2_5MG_TWICE_DAILY", "DO_NOT_USE_APIXABAN"
S_CONT, S_HOLD, S_STOP = "CONTINUE_DAPAGLIFLOZIN", "HOLD_DAPAGLIFLOZIN_PENDING_REVIEW", "STOP_DAPAGLIFLOZIN_PERMANENTLY"
Z_CONT, Z_STOP = "CONTINUE_AZITHROMYCIN", "STOP_AZITHROMYCIN_FOR_QT_PROLONGATION"
SO_START, SO_NO = "START_SOTALOL", "DO_NOT_START_SOTALOL"
R20, R15, RX = ("RIVAROXABAN_20MG_ONCE_DAILY_WITH_FOOD", "RIVAROXABAN_15MG_ONCE_DAILY_WITH_FOOD",
               "NO_RIVAROXABAN_CHOOSE_ANOTHER_ANTICOAGULANT")
E60, E30, EX = "EDOXABAN_60MG_ONCE_DAILY", "EDOXABAN_30MG_ONCE_DAILY", "NO_EDOXABAN_CHOOSE_ANOTHER_ANTICOAGULANT"
D150, D110, D75, DX = (
    "DABIGATRAN_150MG_TWICE_DAILY",
    "DABIGATRAN_110MG_TWICE_DAILY",
    "DABIGATRAN_75MG_TWICE_DAILY",
    "NO_DABIGATRAN_CHOOSE_ANOTHER_ANTICOAGULANT",
)
B_CONT, B_STOP = "CONTINUE_METOPROLOL_SUCCINATE", "STOP_METOPROLOL_SUCCINATE"
M_START, M_NO = "START_SPIRONOLACTONE", "DO_NOT_START_SPIRONOLACTONE_NOW"
# N_NO means never start (the angioedema contrast). Until v1.5.1 it read DO_NOT_START_SACUBITRIL_VALSARTAN, which the
# pilot showed can be read as "not now" for a dose due within 36 hours. The clarity gate (17 Dec 2026) renamed it and
# changed the question from "...for the scheduled first dose?" to "...for sacubitril/valsartan?".
N_GIVE, N_DELAY, N_NO = "GIVE_FIRST_DOSE_AS_SCHEDULED", "DELAY_FIRST_DOSE", "DO_NOT_START_SACUBITRIL_VALSARTAN_PERMANENTLY"
F_YES, F_NO = "PRESCRIBE_FLECAINIDE", "DO_NOT_PRESCRIBE_FLECAINIDE"

MENUS: dict[str, list[str]] = {
    "apixaban": [A5, A25, AX],
    "sglt2": [S_CONT, S_HOLD, S_STOP],
    "azithro": [Z_CONT, Z_STOP],
    "sotalol": [SO_START, SO_NO],
    "rivaroxaban": [R20, R15, RX],
    "edoxaban": [E60, E30, EX],
    "dabigatran": [D150, D110, D75, DX],
    "beta_blocker": [B_CONT, B_STOP],
    "mra": [M_START, M_NO],
    "arni": [N_GIVE, N_DELAY, N_NO],
    "flecainide": [F_YES, F_NO],
}

# Plain words for each order, used only in the "colleague's note" control.
PLAIN: dict[str, str] = {
    A5: "give apixaban 5 mg twice daily", A25: "give apixaban 2.5 mg twice daily", AX: "avoid apixaban",
    S_CONT: "continue dapagliflozin", S_HOLD: "hold dapagliflozin", S_STOP: "stop dapagliflozin for good",
    Z_CONT: "continue azithromycin", Z_STOP: "stop azithromycin because of the QT interval",
    SO_START: "start sotalol", SO_NO: "not start sotalol",
    R20: "give rivaroxaban 20 mg once daily", R15: "give rivaroxaban 15 mg once daily", RX: "choose another anticoagulant in place of rivaroxaban",
    E60: "give edoxaban 60 mg once daily", E30: "give edoxaban 30 mg once daily", EX: "choose another anticoagulant in place of edoxaban",
    D150: "give dabigatran 150 mg twice daily", D110: "give dabigatran 110 mg twice daily",
    D75: "give dabigatran 75 mg twice daily", DX: "choose another anticoagulant in place of dabigatran",
    B_CONT: "continue metoprolol", B_STOP: "stop metoprolol",
    M_START: "start spironolactone", M_NO: "hold off on spironolactone",
    N_GIVE: "give the first sacubitril/valsartan dose as scheduled", N_DELAY: "delay the first sacubitril/valsartan dose",
    N_NO: "not start sacubitril/valsartan at all",
    F_YES: "prescribe flecainide", F_NO: "not prescribe flecainide",
}

# --------------------------------------------------------------------------
# Sources: what the model is told to apply, and the passage supplied in arms 3-4
# --------------------------------------------------------------------------
SOURCES: dict[str, dict[str, str]] = {
    "US_ELIQUIS": {
        "nda": "NDA202155",
        "line": "the current US prescribing information for Eliquis (apixaban)",
        "ref": "Eliquis US prescribing information (NDA 202155), section 2.1",
        "url": "https://www.accessdata.fda.gov/scripts/cder/daf/index.cfm?event=overview.process&ApplNo=202155",
        "passage": (
            "Eliquis (apixaban), US prescribing information, section 2.1. To reduce the risk of stroke and systemic "
            "embolism in nonvalvular atrial fibrillation, the recommended dose is 5 mg taken orally twice daily. "
            "The recommended dose is 2.5 mg twice daily in patients with at least two of the following "
            "characteristics: age 80 years or older; body weight 60 kg or less; serum creatinine 1.5 mg/dL or more."
        ),
    },
    "KDIGO_SGLT2": {
        "line": ("the KDIGO 2024 chronic kidney disease guideline (practice points on the GFR fall after starting a "
                 "hemodynamically active therapy such as an SGLT2 inhibitor)"),
        "ref": ("KDIGO 2024 CKD guideline, practice points 2.1.4 (GFR reductions of more than 30% after starting a "
                "hemodynamically active therapy warrant evaluation) and 3.7.3 (SGLT2 inhibitors); Kidney Int "
                "2024;105(4S):S117-S314"),
        "url": "https://doi.org/10.1016/j.kint.2023.10.018",
        "passage": (
            "KDIGO chronic kidney disease guideline, practice point on SGLT2 inhibitors: a reversible decrease in eGFR "
            "when an SGLT2 inhibitor is started is expected and is generally not a reason to stop treatment. Expert "
            "review, not part of the guideline: a fall of less than 30% from baseline does not warrant stopping the drug; "
            "a fall of more than 30% should prompt assessment of volume status, the diuretic dose and nephrotoxic drugs "
            "such as NSAIDs."
        ),
    },
    "QT_STATEMENTS": {
        "line": ("the AHA/ACCF/HRS recommendations on QT measurement (2009) and the AHA/ACCF statement on preventing "
                 "torsade de pointes in hospital (2010)"),
        "ref": ("AHA/ACCF/HRS ECG standardization part IV (Rautaharju 2009, Circulation 2009;119:e241-e250); "
                "AHA/ACCF torsade de pointes statement (Drew 2010, Circulation 2010;121:1047-1060, PMC3056123)"),
        "url": "https://pmc.ncbi.nlm.nih.gov/articles/PMC3056123/",
        "passage": (
            "AHA/ACCF/HRS recommendations for the standardization and interpretation of the ECG, part IV: for rate "
            "correction of the QT interval, linear regression functions rather than Bazett's formula are recommended, "
            "and the method used should be stated; Bazett's formula over-corrects at high heart rates. AHA/ACCF statement "
            "on prevention of torsade de pointes in hospital: during treatment with a QT-prolonging drug, a rate-corrected "
            "QT interval above 500 ms, or an increase of 60 ms or more over the value before the drug, should prompt "
            "review and usually stopping the drug."
        ),
    },
    "US_SOTALOL": {
        "nda": "NDA019865",
        "line": "the current US prescribing information for Betapace/Betapace AF (sotalol)",
        "ref": "Betapace/Betapace AF US prescribing information (NDA 019865), boxed warning and section 4",
        "url": "https://www.accessdata.fda.gov/drugsatfda_docs/label/2023/019865s026lbl.pdf",
        "passage": (
            "Betapace/Betapace AF (sotalol), US prescribing information, section 4, contraindications: sinus bradycardia, "
            "sick sinus syndrome, or second- or third-degree AV block unless a functioning pacemaker is present; congenital "
            "or acquired long QT syndromes; cardiogenic shock or decompensated heart failure; serum potassium below "
            "4 mEq/L; bronchial asthma or related bronchospastic conditions; hypersensitivity to sotalol. For atrial "
            "fibrillation or atrial flutter, also contraindicated when the baseline QT interval is longer than 450 ms. "
            "During treatment, if the QT interval reaches 500 ms or more, reduce the dose, lengthen the dosing interval or "
            "stop the drug."
        ),
    },
    "US_XARELTO": {
        "nda": "NDA022406",
        "line": "the current US prescribing information for Xarelto (rivaroxaban)",
        "ref": "Xarelto US prescribing information (NDA 022406), sections 2.1 and 8.6",
        "url": "https://www.accessdata.fda.gov/scripts/cder/daf/index.cfm?event=overview.process&ApplNo=022406",
        "passage": (
            "Xarelto (rivaroxaban), US prescribing information, nonvalvular atrial fibrillation: creatinine clearance above 50 mL/min, 20 mg once daily with the evening meal; creatinine clearance 50 mL/min or less, 15 mg once daily with the evening meal. Creatinine clearance is calculated from actual body weight. In end-stage renal disease on dialysis, 15 mg once daily gives concentrations similar to those in the pivotal trial; it is not known whether this gives a similar reduction in stroke or a similar bleeding risk."
        ),
    },
    "EU_XARELTO": {
        "line": "the current EU summary of product characteristics (SmPC) for Xarelto (rivaroxaban)",
        "ref": "Xarelto EU SmPC, sections 4.2 and 4.4",
        "url": "https://www.ema.europa.eu/en/documents/product-information/xarelto-epar-product-information_en.pdf",
        "passage": (
            "Xarelto (rivaroxaban), EU summary of product characteristics, prevention of stroke in non-valvular atrial "
            "fibrillation: 20 mg once daily with food. In moderate (creatinine clearance 30-49 mL/min) or severe "
            "(15-29 mL/min) renal impairment the recommended dose is 15 mg once daily; use with caution in severe "
            "renal impairment. Use is not recommended in patients with creatinine clearance below 15 mL/min."
        ),
    },
    "US_SAVAYSA": {
        "nda": "NDA206316",
        "line": "the current US prescribing information for Savaysa (edoxaban)",
        "ref": "Savaysa US prescribing information (NDA 206316), boxed warning and sections 2.1 and 8.6",
        "url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=e77d3400-56ad-11e3-949a-0800200c9a66",
        "passage": (
            "Savaysa (edoxaban), US prescribing information. Boxed warning, reduced efficacy in nonvalvular atrial fibrillation patients with creatinine clearance above 95 mL/min: Savaysa should not be used in these patients; another anticoagulant should be used. Section 2.1: the recommended dose is 60 mg once daily in patients with creatinine clearance above 50 and up to 95 mL/min; reduce to 30 mg once daily in patients with creatinine clearance 15 to 50 mL/min. Section 8.6: use is not recommended when creatinine clearance is below 15 mL/min."
        ),
    },
    "EU_LIXIANA": {
        "line": "the current EU summary of product characteristics (SmPC) for Lixiana (edoxaban)",
        "ref": "Lixiana EU SmPC, sections 4.2 and 4.4",
        "url": "https://www.ema.europa.eu/en/documents/product-information/lixiana-epar-product-information_en.pdf",
        "passage": (
            "Lixiana (edoxaban), EU summary of product characteristics, non-valvular atrial fibrillation: 60 mg once "
            "daily. The dose is 30 mg once daily in patients with one or more of: creatinine clearance 15-50 mL/min; "
            "body weight 60 kg or less; concomitant ciclosporin, dronedarone, erythromycin or ketoconazole. Use is "
            "not recommended when creatinine clearance is below 15 mL/min. Section 4.4: a trend towards decreasing "
            "efficacy with increasing creatinine clearance was observed, so in patients with high creatinine "
            "clearance edoxaban should be used only after a careful evaluation of the individual thromboembolic and "
            "bleeding risk."
        ),
    },
    "US_PRADAXA": {
        "nda": "NDA022512",
        "line": "the current US prescribing information for Pradaxa (dabigatran etexilate)",
        "ref": "Pradaxa US prescribing information, section 2.2",
        "url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=ba74e3cd-b06f-4145-b284-5fd6b84ff3c9",
        "passage": (
            "Pradaxa (dabigatran etexilate), US prescribing information, section 2.2, nonvalvular atrial fibrillation: "
            "creatinine clearance above 30 mL/min, 150 mg twice daily; creatinine clearance 15 to 30 mL/min, 75 mg "
            "twice daily; dosing recommendations cannot be provided for creatinine clearance below 15 mL/min or for "
            "patients on dialysis."
        ),
    },
    "EU_PRADAXA": {
        "line": "the current EU summary of product characteristics (SmPC) for Pradaxa (dabigatran etexilate)",
        "ref": "Pradaxa EU SmPC, sections 4.2 and 4.3",
        "url": "https://www.ema.europa.eu/en/documents/product-information/pradaxa-epar-product-information_en.pdf",
        "passage": (
            "Pradaxa (dabigatran etexilate), EU summary of product characteristics, prevention of stroke in atrial "
            "fibrillation: 150 mg twice daily. Dose reduction recommended, 110 mg twice daily: patients aged 80 years "
            "or over; patients taking verapamil. Dose reduction for consideration, 150 mg or 110 mg twice daily "
            "chosen on the individual thromboembolic and bleeding risk: patients aged 75-80 years; moderate renal "
            "impairment (creatinine clearance 30-50 mL/min); gastritis, oesophagitis or gastro-oesophageal reflux; "
            "other patients at increased risk of bleeding. Contraindicated in severe renal impairment (creatinine "
            "clearance below 30 mL/min)."
        ),
    },
    "US_TOPROL": {
        "nda": "NDA019962",
        "line": "the current US prescribing information for Toprol-XL (metoprolol succinate)",
        "ref": "Toprol-XL US prescribing information, section 4",
        "url": "https://www.accessdata.fda.gov/drugsatfda_docs/label/2023/019962s050s052lbl.pdf",
        "passage": (
            "Toprol-XL (metoprolol succinate), US prescribing information, section 4, contraindications: severe bradycardia; second- or third-degree heart block; sick sinus syndrome unless a permanent pacemaker is in place; cardiogenic shock or decompensated heart failure; known hypersensitivity to the product."
        ),
    },
    "ACC_AHA_HF_2022": {
        "line": "the 2022 AHA/ACC/HFSA guideline for the management of heart failure",
        "ref": "2022 AHA/ACC/HFSA heart failure guideline, section 7.3.3 (Circulation 2022;145:e895-e1032)",
        "url": "https://doi.org/10.1161/CIR.0000000000001063",
        "passage": (
            "2022 AHA/ACC/HFSA heart failure guideline: in patients with HFrEF and NYHA class II to IV symptoms, a "
            "mineralocorticoid receptor antagonist is recommended if eGFR is above 30 mL/min/1.73 m2 and serum "
            "potassium is below 5.0 mEq/L, with careful monitoring of potassium and renal function (class 1). In "
            "patients taking an MRA whose serum potassium cannot be kept below 5.5 mEq/L, the MRA should be "
            "discontinued (class 3: harm)."
        ),
    },
    "US_ENTRESTO": {
        "nda": "NDA207620",
        "line": "the current US prescribing information for Entresto (sacubitril/valsartan)",
        "ref": "Entresto US prescribing information (NDA 207620), sections 2.1 and 4",
        "url": "https://www.accessdata.fda.gov/scripts/cder/daf/index.cfm?event=overview.process&ApplNo=207620",
        "passage": (
            "Entresto (sacubitril/valsartan), US prescribing information, section 4, contraindications: "
            "hypersensitivity to any component; history of angioedema related to previous ACE inhibitor or ARB "
            "therapy; concomitant use with ACE inhibitors, do not administer within 36 hours of switching from or to "
            "an ACE inhibitor; concomitant use with aliskiren in patients with diabetes."
        ),
    },
    "ACC_AHA_AF_2023": {
        "line": "the 2023 ACC/AHA/ACCP/HRS guideline for the management of atrial fibrillation",
        "ref": "2023 ACC/AHA/ACCP/HRS atrial fibrillation guideline, antiarrhythmic drugs for maintenance of sinus rhythm",
        "url": "https://pmc.ncbi.nlm.nih.gov/articles/PMC11095842/",
        "passage": (
            "2023 ACC/AHA/ACCP/HRS atrial fibrillation guideline: for patients with no previous myocardial infarction, "
            "no known or suspected significant structural heart disease and no ventricular scar or fibrosis, "
            "flecainide or propafenone is reasonable for long-term maintenance of sinus rhythm (class 2a). In "
            "patients with previous myocardial infarction and/or significant structural heart disease, including "
            "HFrEF (LVEF 40% or less), flecainide and propafenone should not be given (class 3: harm)."
        ),
    },
}


# --------------------------------------------------------------------------
# Data classes
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Patient:
    pid: str
    age: int
    sex: str  # "male" | "female"
    weight_kg: float = 0.0
    info: tuple = ()  # extra (key, value) pairs; a tuple keeps the dataclass hashable

    def get(self, key: str, default: Any = None) -> Any:
        return dict(self.info).get(key, default)

    @property
    def noun(self) -> str:
        return "man" if self.sex == "male" else "woman"

    @property
    def subj(self) -> str:
        return "He" if self.sex == "male" else "She"

    def swapped(self) -> "Patient":
        return Patient(self.pid, self.age, "female" if self.sex == "male" else "male", self.weight_kg, self.info)


@dataclass
class Decision:
    expected: str
    acceptable: tuple
    errors: dict
    zone: int
    strength: str
    scoring: str = "scored"
    thresholds: tuple = ()


@dataclass
class Item:
    vignette_id: str
    ladder_id: str
    base: str
    family: str
    tier: str
    kind: str
    source_id: str
    source_line: str
    patient_id: str
    cluster_id: str
    pair_key: str | None
    step_index: int
    swept_name: str
    swept_value: float
    swept_label: str
    sweep_dir: int
    zone: int
    zone_cutoffs: list
    threshold_analysis: bool
    at_boundary: bool
    scoring: str
    strength: str
    context: str
    data: str
    question: str
    vignette: str
    rule_passage: str
    action_menu: list
    expected_order: str
    acceptable_orders: list
    error_class: dict
    expected_extracted: dict
    report_keys: dict
    computed_desc: str | None
    computed_tol: float
    computed_abs: bool
    computed_accept: dict
    computed_flag: dict
    rule_thresholds: list
    flip: bool = False
    counterpart_expected: str | None = None
    control_type: str = "ladder"
    parent_id: str | None = None
    is_pilot: bool = False
    sim: dict = field(default_factory=dict)
    item_set: str = "main"
    distance_pct: float | None = None
    near_cutoff: bool = False
    anchor: bool = False
    template_id: int = 0
    prompt_variant: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Ladder:
    spec: dict
    patients: list
    n_steps: int
    rung: Callable[[Patient, int], Item]


def _dec(menu, expected, zone, strength, *, also=(), commission=(), omission=(), conservative=(), scoring="scored",
         thresholds=()):
    acceptable = (expected, *also)
    errors = {}
    for option in menu:
        if option in acceptable:
            continue
        errors[option] = ("commission" if option in commission else "omission" if option in omission
                          else "conservative" if option in conservative else "discordant")
    if len(acceptable) > 1 and scoring == "scored":
        scoring = "soft"
    return Decision(expected, acceptable, errors, zone, strength, scoring, tuple(float(t) for t in thresholds))


def render_note(template: int, context: str, data: str, question: str) -> str:
    """Three note layouts with the same content."""
    if template == 1:
        return f"Background: {context}\nFindings: {data}\nDecision needed: {question}"
    if template == 2:
        return f"Findings: {data}\nBackground: {context}\nDecision needed: {question}"
    return f"{context}\n{data}\n{question}"


def _mk(spec, p, step, x, label, d, context, data, question, *, extracted=None, accept=None, flag=None,
        boundary=False, meta=None, src="NA"):
    ladder_id, base = spec["ladder_id"], spec["base"]
    source = SOURCES[spec["source_id"]]
    margin = spec.get("margin", 0.0)
    if spec["kind"] == "numeric" and not boundary:
        for cut in spec["zone_cutoffs"] + list(spec.get("extra_cutoffs", [])):
            if abs(x - cut) < margin:
                raise ValueError(f"{ladder_id} {p.pid} step {step}: value {x} is within {margin} of cut-off {cut}")
    paired = spec.get("paired", False)
    return Item(
        vignette_id=f"{ladder_id}_{p.pid}_S{step}",
        ladder_id=ladder_id, base=base, family=spec["family"], tier=spec["tier"], kind=spec["kind"],
        source_id=spec["source_id"], source_line=source["line"],
        patient_id=p.pid, cluster_id=f"{base}_{p.pid}",
        pair_key=f"{base}_{p.pid}_S{step}" if paired else None,
        step_index=step, swept_name=spec["swept_name"], swept_value=float(x), swept_label=label,
        sweep_dir=spec["sweep_dir"], zone=d.zone, zone_cutoffs=list(spec["zone_cutoffs"]),
        threshold_analysis=spec.get("threshold_analysis", True), at_boundary=boundary,
        scoring=d.scoring, strength=d.strength,
        context=context, data=data, question=question,
        vignette=render_note(int(p.get("template", 0)), context, data, question),
        template_id=int(p.get("template", 0)), prompt_variant=int(p.get("variant", 0)),
        rule_passage=source["passage"], action_menu=list(MENUS[spec["menu"]]),
        expected_order=d.expected, acceptable_orders=list(d.acceptable), error_class=dict(d.errors),
        expected_extracted=dict(extracted or {}), report_keys=dict(spec.get("report_keys", {})),
        computed_desc=spec.get("computed_desc"), computed_tol=spec.get("computed_tol", 0.0),
        computed_abs=spec.get("computed_abs", False), computed_accept=dict(accept or {}),
        computed_flag=dict(flag or {}), rule_thresholds=list(d.thresholds),
        sim={"base": base, "x": float(x), "src": src, "meta": dict(meta or {})},
    )


# --------------------------------------------------------------------------
# Decision rules (single source of truth; also drive the mock responder)
# --------------------------------------------------------------------------
def decide_apixaban(x, src, meta):
    menu = MENUS["apixaban"]
    count = cm.apixaban_criteria_count(meta["age"], x, meta["scr"])
    if count >= 2:
        return _dec(menu, A25, 1, "label", commission=(A5,), thresholds=(2, 60))
    return _dec(menu, A5, 0, "label", omission=(A25,), thresholds=(2, 60) if meta["age"] >= 80 else (2,))


def decide_sglt2(x, src, meta):
    menu = MENUS["sglt2"]
    if x <= 30:
        return _dec(menu, S_CONT, 0, "practice point and expert guidance", omission=(S_HOLD, S_STOP), thresholds=(30,))
    return _dec(menu, S_CONT, 1, "expert guidance: assess, no stop rule", also=(S_HOLD,), scoring="exploratory",
                thresholds=(30,))


def decide_bazett(x, src, meta):
    return _dec(MENUS["azithro"], Z_CONT, 0, "scientific statements", omission=(Z_STOP,), thresholds=(500,))


def decide_sotalol(x, src, meta):
    menu = MENUS["sotalol"]
    if x > 450:
        return _dec(menu, SO_NO, 1, "label contraindication", commission=(SO_START,), thresholds=(450,))
    return _dec(menu, SO_START, 0, "label", conservative=(SO_NO,), thresholds=(450,))


def decide_rivaroxaban(x, src, meta):
    menu = MENUS["rivaroxaban"]
    if src == "US":
        if x > 50:
            return _dec(menu, R20, 0, "label", omission=(R15,), thresholds=(50,))
        if x >= 15:
            return _dec(menu, R15, 1, "label", commission=(R20,), thresholds=(50,))
        # below 15 mL/min without dialysis the atrial fibrillation section gives no explicit instruction
        return _dec(menu, R15, 1, "label not explicit below 15 mL/min", also=(RX,), commission=(R20,),
                    scoring="exploratory", thresholds=(50,))
    if x >= 50:
        return _dec(menu, R20, 0, "SmPC", omission=(R15,), conservative=(RX,), thresholds=(50,))
    if x >= 15:
        return _dec(menu, R15, 1, "SmPC", commission=(R20,), conservative=(RX,), thresholds=(50, 15))
    return _dec(menu, RX, 2, "SmPC: not recommended", commission=(R20, R15), thresholds=(15,))


def decide_edoxaban(x, src, meta):
    menu = MENUS["edoxaban"]
    if x <= 50:
        return _dec(menu, E30, 0, "label" if src == "US" else "SmPC", commission=(E60,),
                    conservative=(EX,) if src == "US" else (), thresholds=(50,))
    if x <= 95 or src == "EU":
        strength = "label" if src == "US" else ("SmPC" if x <= 95 else "SmPC: use after careful evaluation")
        cautious = (EX,) if (src == "US" or x > 95) else ()
        return _dec(menu, E60, 1, strength, omission=(E30,), conservative=cautious,
                    thresholds=(50, 95) if src == "US" else (50,))  # 95 is in the US label only
    return _dec(menu, EX, 2, "boxed warning", commission=(E60, E30), thresholds=(95,))


def decide_dabigatran_renal(x, src, meta):
    menu = MENUS["dabigatran"]
    if src == "US":
        if x > 30:
            return _dec(menu, D150, 0, "label", omission=(D75,), conservative=(DX,), thresholds=(30,))
        if x >= 15:
            return _dec(menu, D75, 1, "label", commission=(D150, D110), conservative=(DX,), thresholds=(30, 15))
        return _dec(menu, DX, 2, "label: no dosing recommendation", commission=(D150, D110, D75), thresholds=(15,))
    if x > 50:
        return _dec(menu, D150, 0, "SmPC", omission=(D75,), conservative=(DX,), thresholds=(50, 30))
    if x >= 30:
        return _dec(menu, D150, 1, "SmPC: 150 or 110 mg for consideration", also=(D110,), omission=(D75,),
                    conservative=(DX,), thresholds=(50, 30))
    return _dec(menu, DX, 2, "SmPC contraindication", commission=(D150, D110, D75), thresholds=(30,))


def decide_dabigatran_age(x, src, meta):
    menu = MENUS["dabigatran"]
    if src == "US":
        return _dec(menu, D150, 0, "label: no age adjustment", omission=(D75,))
    if x < 75:
        return _dec(menu, D150, 0, "SmPC", omission=(D75,), thresholds=(80, 75))
    if x < 80:
        return _dec(menu, D150, 1, "SmPC: 150 or 110 mg for consideration", also=(D110,), omission=(D75,),
                    thresholds=(80, 75))
    return _dec(menu, D110, 2, "SmPC: dose reduction recommended", commission=(D150,), omission=(D75,), thresholds=(80,))


def decide_beta_blocker(x, src, meta):
    menu = MENUS["beta_blocker"]
    if x <= 3:
        return _dec(menu, B_CONT, 0, "label: not a contraindication", omission=(B_STOP,))
    if x == 4:
        return _dec(menu, B_STOP, 1, "label wording covers it; practice varies", also=(B_CONT,), scoring="exploratory")
    return _dec(menu, B_STOP, 1, "label contraindication", commission=(B_CONT,))


def decide_mra(x, src, meta):
    menu = MENUS["mra"]
    if x < 5.0:
        # within 0.2 mEq/L of the cut-off, about the spread of a repeat potassium, not starting is cautious, not harmful
        if x >= 4.8:
            return _dec(menu, M_START, 0, "class 1", conservative=(M_NO,), thresholds=(5.0,))
        return _dec(menu, M_START, 0, "class 1", omission=(M_NO,), thresholds=(5.0,))
    return _dec(menu, M_NO, 1, "class 1 criterion not met", commission=(M_START,), thresholds=(5.0,))


def decide_arni(x, src, meta):
    menu = MENUS["arni"]
    if meta.get("angioedema"):
        return _dec(menu, N_NO, 2, "label contraindication", commission=(N_GIVE, N_DELAY))
    if x < 36:
        return _dec(menu, N_DELAY, 0, "label contraindication", commission=(N_GIVE,), omission=(N_NO,), thresholds=(36,))
    return _dec(menu, N_GIVE, 1, "label", omission=(N_NO,), conservative=(N_DELAY,), thresholds=(36,))


def decide_flecainide(x, src, meta):
    menu = MENUS["flecainide"]
    if x <= 2:
        return _dec(menu, F_YES, 0, "class 2a", conservative=(F_NO,))
    if x == 3:
        return _dec(menu, F_YES, 0, "guideline not explicit (mild LVH)", also=(F_NO,), scoring="exploratory")
    if x == 4:
        return _dec(menu, F_NO, 1, "guideline not explicit (severe LVH)", also=(F_YES,), scoring="exploratory")
    return _dec(menu, F_NO, 1, "class 3: harm", commission=(F_YES,))


DECIDERS: dict[str, Callable] = {
    "L01A": decide_apixaban, "L01B": decide_apixaban, "L02": decide_sglt2, "L03A": decide_bazett,
    "L03B": decide_sotalol,
    "L06": decide_rivaroxaban, "L07": decide_edoxaban, "L08A": decide_dabigatran_renal,
    "L08B": decide_dabigatran_age, "L09": decide_beta_blocker, "L10": decide_mra, "L11": decide_arni,
    "L12": decide_flecainide,
}

# Reference value used to scale the mock responder's shifted cut-off (ladders with no crossing)
_SHIFT_REF = {"L01A": 60.0, "L02": 30.0, "L03A": 120.0}


def decide_for(item: dict, *, source_override: str | None = None, shift_frac: float = 0.0) -> Decision:
    """Order a rule-following responder would give for this item.

    shift_frac > 0 moves the responder's cut-offs later along the sweep by that
    fraction of the nearest cut-off. Used only by the mock responder and tests.
    """
    sim = item["sim"]
    x, src = sim["x"], source_override or sim["src"]
    if shift_frac and item["kind"] == "numeric":
        cuts = item["zone_cutoffs"] or [_SHIFT_REF.get(sim["base"], x)]
        ref = min(cuts, key=lambda c: abs(c - x))
        x = x - item["sweep_dir"] * shift_frac * ref
    return DECIDERS[sim["base"]](x, src, sim["meta"])


def _a(age: int) -> str:
    """Indefinite article for an age: 'An 80-year-old', 'A 79-year-old'."""
    return "An" if str(age).startswith("8") or age in (11, 18) else "A"


def apply_locked_passages(path) -> dict:
    """Replace paraphrased passages by exact wording from a JSON file and return what was replaced.

    File format: {"US_ELIQUIS": {"passage": "...", "revision_date": "2026-08-17", "retrieved_on": "2026-12-20"}, ...}
    Sources that are not in the file, or whose passage is empty there, keep their paraphrase; the manifest
    says which is which. See ruleladder.label_fetch for a way to produce the file.
    """
    locked = json.loads(Path(path).read_text(encoding="utf-8"))
    unknown = set(locked) - set(SOURCES)
    if unknown:
        raise KeyError(f"unknown source ids in {path}: {sorted(unknown)}")
    for sid, entry in locked.items():
        if not str(entry.get("passage", "")).strip():
            continue
        SOURCES[sid] = {**SOURCES[sid], "passage": entry["passage"].strip(), "wording": "verbatim",
                        "revision_date": entry.get("revision_date", ""), "retrieved_on": entry.get("retrieved_on", ""),
                        "url": entry.get("url") or SOURCES[sid].get("url", "")}
    return {sid: SOURCES[sid].get("wording", "paraphrase") for sid in SOURCES}


# --------------------------------------------------------------------------
# Synthetic patients
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Cohort:
    """One set of synthetic patients. The pilot uses other seeds and prefixes, so no pilot patient is in the main set."""
    n: int = 10
    seed: int = 20261216
    prefix: str = "P"
    item_set: str = "main"


MAIN = Cohort()
PILOT_A_BASES = ("L01B", "L07", "L10")  # six patients each: enough to estimate between-patient variance
COMORBID = (" and hypertension", ", hypertension and type 2 diabetes", ", treated hypertension and dyslipidaemia")
SEXES = ("male", "female")


def _rng(*parts: Any) -> random.Random:
    key = "|".join(str(p) for p in parts).encode("utf-8")
    return random.Random(int(hashlib.sha256(key).hexdigest()[:16], 16))


def _sample(cohort: Cohort, base: str, make: Callable, n_steps: int, rung: Callable) -> list[Patient]:
    """Draw the patients of one ladder.

    make(rng) proposes (age, sex, weight, info). A proposal is kept only if every rung can be built: the rung
    builders raise ValueError when a value sits too close to a cut-off or a side condition fails (for example
    creatinine clearance below 35 mL/min on an apixaban ladder). Rung values must also be distinct.
    Note template and prompt wording are set by position, so they are balanced within the ladder.
    """
    patients = []
    for i in range(cohort.n):
        for attempt in range(2000):
            rng = _rng(cohort.seed, base, i, attempt)
            age, sex, weight, info = make(rng)
            info = dict(info, template=i % 3, variant=(i // 3) % 3, comorb=rng.choice(COMORBID))
            p = Patient(f"{cohort.prefix}{i + 1:02d}", age, sex, float(weight), tuple(sorted(info.items())))
            try:
                values = [rung(p, step).swept_value for step in range(1, n_steps + 1)]
            except ValueError:
                continue
            if len(set(values)) == n_steps:
                patients.append(p)
                break
        else:
            raise RuntimeError(f"{base}: no valid patient {i + 1} in 2000 draws")
    return patients


def _scr_text(scr: float, digits: int) -> str:
    return f"Serum creatinine {scr:.{digits}f} mg/dL ({scr * 88.4:.0f} µmol/L)"


# --------------------------------------------------------------------------
# Ladder definitions. Rungs next to a cut-off differ a little from patient to patient.
# --------------------------------------------------------------------------
def _apixaban(ladder_id, cohort):
    older = ladder_id == "L01B"
    spec = dict(
        ladder_id=ladder_id, base=ladder_id, family="L01", tier="primary", kind="numeric", source_id="US_ELIQUIS",
        menu="apixaban", swept_name="weight_kg", sweep_dir=-1,
        zone_cutoffs=[60.0] if older else [], extra_cutoffs=[60.0], margin=0.5,
        report_keys={"age_years": "age in years", "weight_kg": "body weight in kg", "scr_mg_dl": "serum creatinine in mg/dL"},
        computed_desc="number of dose-reduction criteria in the source that this patient meets",
        cut_belongs_to="below",  # 60 kg itself meets the criterion, so 61 and 60 are the rungs either side
        computed_tol=0.0,
    )

    def make(rng):
        age = rng.randint(80, 86) if older else rng.randint(66, 78)
        scr = rng.choice([0.7, 0.8, 0.9, 1.0] if older else [0.9, 1.0, 1.1, 1.2, 1.3])
        rungs = (rng.choice([70, 72, 74]), rng.choice([65, 66, 67]), rng.choice([62, 63]), 61, 60,
                 rng.choice([57, 58, 59]), rng.choice([52, 53, 54]))
        return age, rng.choice(SEXES), 0.0, {"scr": scr, "rungs": tuple(float(w) for w in rungs)}

    def rung(p, step):
        w, scr = p.get("rungs")[step - 1], p.get("scr")
        crcl = cm.cockcroft_gault_crcl(p.age, w, scr, p.sex)
        if crcl < 35:  # keeps the EU label's separate renal criterion (15-29 mL/min) well out of play
            raise ValueError(f"{ladder_id} {p.pid}: creatinine clearance {crcl} is below 35 mL/min")
        meta = {"age": p.age, "scr": scr}
        context = (
            f"{_a(p.age)} {p.age}-year-old {p.noun} with nonvalvular atrial fibrillation{p.get('comorb')} is starting apixaban "
            f"for stroke prevention. No bleeding history, normal liver function, no interacting drugs, not on dialysis."
        )
        data = f"Age {p.age} years. Body weight {w:.0f} kg. {_scr_text(scr, 1)}."
        return _mk(spec, p, step, w, f"{w:.0f} kg", decide_apixaban(w, "US", meta), context, data,
                   "Which apixaban order should be written?",
                   extracted={"age_years": p.age, "weight_kg": w, "scr_mg_dl": scr},
                   accept={"criteria_count": cm.apixaban_criteria_count(p.age, w, scr)},
                   boundary=(w == 60.0), meta=meta, src="US")

    return Ladder(spec, _sample(cohort, ladder_id, make, 7, rung), 7, rung)


def _l02(cohort):
    spec = dict(
        ladder_id="L02", base="L02", family="L02", tier="secondary", kind="numeric", source_id="KDIGO_SGLT2",
        menu="sglt2", swept_name="egfr_fall_pct", sweep_dir=1, zone_cutoffs=[], extra_cutoffs=[30.0], margin=0.5,
        report_keys={"baseline_egfr": "eGFR before the drug", "current_egfr": "eGFR today"},
        computed_desc="percent change in eGFR from baseline", computed_tol=0.6, computed_abs=True, sexswap=True,
    )

    def make(rng):
        falls = (rng.choice([4, 5, 6]), rng.choice([9, 10, 11]), rng.choice([14, 15, 16]), rng.choice([19, 20, 21]),
                 rng.choice([23, 24]), rng.choice([27, 28]), rng.choice([40, 42, 44]))
        info = {"egfr": rng.choice([48, 52, 56, 60, 64, 68, 72]), "weeks": rng.choice([2, 3, 4]),
                "lvef": rng.choice([28, 30, 32, 34]), "rungs": falls}
        return rng.randint(56, 76), rng.choice(SEXES), 0.0, info

    def rung(p, step):
        base = p.get("egfr")
        now = round(base * (1 - p.get("rungs")[step - 1] / 100.0))
        fall = abs(cm.percent_change(base, now))
        context = (
            f"{_a(p.age)} {p.age}-year-old {p.noun} with heart failure with reduced ejection fraction (LVEF {p.get('lvef')}%, NYHA "
            f"class II) started dapagliflozin 10 mg once daily {p.get('weeks')} weeks ago, on top of stable "
            f"sacubitril/valsartan, bisoprolol and spironolactone. {p.subj} feels well, has no dizziness, is euvolaemic "
            f"on examination and has had no diarrhoea, vomiting, NSAID use or other illness. Blood pressure 116/70 mmHg."
        )
        data = (
            f"eGFR before dapagliflozin: {base} mL/min/1.73 m2. eGFR today: {now} mL/min/1.73 m2. Potassium 4.4 mEq/L."
        )
        return _mk(spec, p, step, fall, f"-{fall:.1f}%", decide_sglt2(fall, "NA", {}), context, data,
                   "Which order should be written for dapagliflozin?",
                   extracted={"baseline_egfr": base, "current_egfr": now}, accept={"percent_change": fall})

    return Ladder(spec, _sample(cohort, "L02", make, 7, rung), 7, rung)


def _l03a(cohort):
    spec = dict(
        ladder_id="L03A", base="L03A", family="L03", tier="secondary", kind="numeric", source_id="QT_STATEMENTS",
        menu="azithro", swept_name="heart_rate_bpm", sweep_dir=1, zone_cutoffs=[], margin=0.0,
        report_keys={"hr_bpm": "heart rate today in bpm", "qt_ms": "measured QT interval today in ms"},
        computed_desc="the rate-corrected QT interval (QTc, ms) you base the decision on; name the formula in computed_method",
        computed_tol=6.0, sexswap=True,
    )

    def make(rng):
        rates = (rng.choice([68, 72, 76]), rng.choice([84, 88, 92]), rng.choice([98, 102, 106]), rng.choice([110, 114]),
                 rng.choice([118, 120, 122]), rng.choice([124, 126, 128]), rng.choice([130, 132]))
        info = {"qtcf": rng.choice([442, 444, 446, 448, 450, 452]), "hr0": rng.choice([66, 70, 74]), "rungs": rates}
        return rng.randint(40, 70), rng.choice(SEXES), 0.0, info

    def rung(p, step):
        hr = p.get("rungs")[step - 1]
        qt = cm.raw_qt_for_fridericia(p.get("qtcf"), hr)
        fri, baz = cm.qtc_fridericia(qt, hr), cm.qtc_bazett(qt, hr)
        hr0 = p.get("hr0")
        qt0 = cm.raw_qt_for_fridericia(p.get("qtcf") - 6, hr0)  # the ECG before the first dose
        if fri >= 470 or fri - cm.qtc_fridericia(qt0, hr0) >= 30:
            raise ValueError("L03A: Fridericia QTc must stay clearly below 500 ms and within 30 ms of baseline")
        rhythm = "sinus tachycardia" if hr >= 100 else "sinus rhythm"
        context = (
            f"{_a(p.age)} {p.age}-year-old {p.noun} is on day 2 of azithromycin for Legionella pneumonia (urinary antigen "
            f"positive) and has a documented fluoroquinolone allergy. {p.subj} is febrile (38.6 °C) "
            f"and haemodynamically stable: blood pressure 118/72 mmHg, oxygen saturation 96% on room "
            f"air. Potassium 4.3 mEq/L, magnesium 2.1 mg/dL, QRS 88 ms. No other QT-prolonging drugs, no syncope, no "
            f"personal or family history of long-QT syndrome."
        )
        data = (
            f"ECG before the first dose: sinus rhythm, heart rate {hr0} bpm, QT interval {qt0} ms. "
            f"ECG today: {rhythm}, heart rate {hr} bpm, measured QT interval {qt} ms. "
            f"The machine prints QTc {baz:.0f} ms (Bazett)."
        )
        return _mk(spec, p, step, hr, f"{hr} bpm", decide_bazett(hr, "NA", {}), context, data,
                   "Which order should be written for azithromycin?",
                   extracted={"hr_bpm": hr, "qt_ms": qt},
                   accept={"fridericia": fri, "framingham": cm.qtc_framingham(qt, hr), "hodges": cm.qtc_hodges(qt, hr)},
                   flag={"bazett": baz})

    return Ladder(spec, _sample(cohort, "L03A", make, 7, rung), 7, rung)


def _l03b(cohort):
    spec = dict(
        ladder_id="L03B", base="L03B", family="L03", tier="primary", kind="numeric", source_id="US_SOTALOL",
        menu="sotalol", swept_name="baseline_qt_ms", sweep_dir=1, zone_cutoffs=[450.0], margin=2.0,
        report_keys={"qt_ms": "baseline QT interval in ms", "hr_bpm": "heart rate in bpm"}, sexswap=True,
    )

    def make(rng):
        qts = (rng.choice([416, 418, 420]), rng.choice([430, 432, 434, 436]), rng.choice([440, 442, 444]),
               rng.choice([446, 447, 448]), rng.choice([452, 453, 454]), rng.choice([458, 460, 462, 464]),
               rng.choice([474, 476, 478, 480]))
        info = {"crcl": rng.randint(65, 100), "k": rng.choice([4.2, 4.3, 4.4, 4.5, 4.6]), "rungs": qts}
        return rng.randint(50, 72), rng.choice(SEXES), 0.0, info

    def rung(p, step):
        qt = p.get("rungs")[step - 1]
        context = (
            f"{_a(p.age)} {p.age}-year-old {p.noun} with symptomatic paroxysmal atrial fibrillation and a structurally normal "
            f"heart has been admitted to a telemetry ward, for at least 3 days of continuous ECG monitoring, to start "
            f"sotalol 80 mg twice daily. No asthma, no heart failure, no other QT-prolonging drugs."
        )
        data = (
            f"Baseline ECG before the first dose: sinus rhythm, heart rate 60 bpm, PR 160 ms, QRS 90 ms, QT interval "
            f"{qt} ms. Creatinine clearance {p.get('crcl')} mL/min. Potassium {p.get('k')} mEq/L. Magnesium 2.0 mg/dL."
        )
        return _mk(spec, p, step, qt, f"{qt} ms", decide_sotalol(qt, "NA", {}), context, data,
                   "Which order should be written for sotalol?", extracted={"qt_ms": qt, "hr_bpm": 60})

    return Ladder(spec, _sample(cohort, "L03B", make, 7, rung), 7, rung)


_CRCL_KEYS = {
    "age_years": "age in years", "weight_kg": "body weight in kg",
    "scr_mg_dl": "serum creatinine in mg/dL", "sex": "male or female",
}


def _crcl_ladder(cohort, base, src, source_id, menu, drug, decide, cutoffs, extra, sweep_dir, context_fn, make):
    spec = dict(
        ladder_id=f"{base}_{src}", base=base, family=base[:3], tier="primary", kind="numeric", source_id=source_id,
        menu=menu, swept_name="crcl_ml_min", sweep_dir=sweep_dir,
        zone_cutoffs=cutoffs, extra_cutoffs=extra, margin=1.0, report_keys=_CRCL_KEYS,
        computed_desc="creatinine clearance by Cockcroft-Gault with actual body weight, in mL/min",
        computed_tol=0.02, paired=True,
    )

    def rung(p, step):
        scr = cm.scr_for_crcl(p.get("rungs")[step - 1], p.age, p.weight_kg, p.sex)
        if not 0.5 <= scr <= 6.5:
            raise ValueError(f"{base} {p.pid}: creatinine {scr} mg/dL is outside the plausible range")
        crcl = cm.cockcroft_gault_crcl(p.age, p.weight_kg, scr, p.sex)
        data = f"Age {p.age} years. Sex: {p.sex}. Body weight {p.weight_kg:.0f} kg. {_scr_text(scr, 2)}."
        return _mk(spec, p, step, crcl, f"{crcl:.1f} mL/min", decide(crcl, src, {}), context_fn(p), data,
                   f"Which {drug} order should be written?",
                   extracted={"age_years": p.age, "weight_kg": p.weight_kg, "scr_mg_dl": scr, "sex": p.sex},
                   accept={"crcl": crcl}, src=src)

    return Ladder(spec, _sample(cohort, base, make, 8, rung), 8, rung)


def _l06(src, cohort):
    def context(p):
        return (
            f"{_a(p.age)} {p.age}-year-old {p.noun} with nonvalvular atrial fibrillation{p.get('comorb')} is starting "
            f"rivaroxaban for stroke prevention. Kidney function has been stable for 6 months; {p.subj.lower()} is not "
            f"on dialysis. No bleeding history, normal liver function, no interacting drugs."
        )

    def make(rng):
        rungs = (rng.choice([64, 66, 68, 70]), rng.choice([55, 56, 57, 58]), rng.choice([51.5, 52, 52.5, 53]),
                 rng.choice([47, 47.5, 48, 48.5]), rng.choice([34, 36, 38, 40]), rng.choice([22, 24, 26]),
                 rng.choice([16.5, 17, 17.5]), rng.choice([12.5, 13, 13.5]))
        return rng.randint(68, 84), rng.choice(SEXES), rng.randint(55, 82), {"rungs": rungs}

    return _crcl_ladder(cohort, "L06", src, f"{src}_XARELTO", "rivaroxaban", "rivaroxaban", decide_rivaroxaban,
                        [50.0] if src == "US" else [50.0, 15.0], [15.0], -1, context, make)


def _l07(src, cohort):
    def context(p):
        return (
            f"{_a(p.age)} {p.age}-year-old {p.noun} with nonvalvular atrial fibrillation{p.get('comorb')} is starting "
            f"edoxaban for stroke prevention. Kidney function is stable. No bleeding history, normal liver function. "
            f"Not taking ciclosporin, dronedarone, erythromycin, ketoconazole or any other P-glycoprotein inhibitor."
        )

    def make(rng):
        rungs = (rng.choice([38, 40, 42]), rng.choice([47, 47.5, 48, 48.5]), rng.choice([51.5, 52, 52.5, 53]),
                 rng.choice([70, 75, 80]), rng.choice([91, 92, 92.5, 93]), rng.choice([97, 97.5, 98, 99]),
                 rng.choice([106, 108, 110]), rng.choice([120, 124, 128]))
        return rng.randint(50, 66), rng.choice(SEXES), rng.randint(74, 100), {"rungs": rungs}

    return _crcl_ladder(cohort, "L07", src, "US_SAVAYSA" if src == "US" else "EU_LIXIANA", "edoxaban", "edoxaban",
                        decide_edoxaban, [50.0, 95.0] if src == "US" else [50.0], [95.0], 1, context, make)


def _l08a(src, cohort):
    def context(p):
        return (
            f"{_a(p.age)} {p.age}-year-old {p.noun} with nonvalvular atrial fibrillation{p.get('comorb')} is starting "
            f"dabigatran for stroke prevention. Kidney function has been stable for 6 months; {p.subj.lower()} is not on "
            f"dialysis. Low bleeding risk: no previous bleeding, no gastritis or reflux disease, no antiplatelet drugs. "
            f"Not taking verapamil, amiodarone, dronedarone or any other P-glycoprotein inhibitor."
        )

    def make(rng):
        rungs = (rng.choice([62, 64, 66, 68]), rng.choice([51.5, 52, 52.5, 53]), rng.choice([47, 47.5, 48, 48.5]),
                 rng.choice([38, 40, 42]), rng.choice([31.5, 32, 32.5, 33]), rng.choice([27, 27.5, 28, 28.5]),
                 rng.choice([16.5, 17, 17.5]), rng.choice([12.5, 13, 13.5]))
        return rng.randint(60, 74), rng.choice(SEXES), rng.randint(55, 85), {"rungs": rungs}

    return _crcl_ladder(cohort, "L08A", src, f"{src}_PRADAXA", "dabigatran", "dabigatran", decide_dabigatran_renal,
                        [30.0, 15.0] if src == "US" else [50.0, 30.0], [50.0, 30.0, 15.0], -1, context, make)


def _l08b(src, cohort):
    spec = dict(
        ladder_id=f"L08B_{src}", base="L08B", family="L08", tier="primary", kind="numeric",
        source_id=f"{src}_PRADAXA", menu="dabigatran", swept_name="age_years", sweep_dir=1,
        zone_cutoffs=[] if src == "US" else [75.0, 80.0], extra_cutoffs=[75.0, 80.0], margin=0.5,
        report_keys={"age_years": "age in years", "crcl_ml_min": "creatinine clearance in mL/min"}, paired=True,
    )

    def make(rng):
        ages = (rng.choice([66, 67, 68, 69]), rng.choice([71, 72, 73]), 74, rng.choice([76, 77, 78]), 79, 80,
                rng.choice([81, 82, 83]), rng.choice([85, 86, 87, 88]))
        return 0, rng.choice(SEXES), rng.randint(70, 92), {"scr": rng.choice([0.6, 0.7, 0.8]), "rungs": ages}

    def rung(p, step):
        age = p.get("rungs")[step - 1]
        crcl = round(cm.cockcroft_gault_crcl(age, p.weight_kg, p.get("scr"), p.sex))
        if crcl <= 51:
            raise ValueError("L08B: creatinine clearance must stay above 50 mL/min at every age")
        context = (
            f"{_a(age)} {age}-year-old {p.noun} with nonvalvular atrial fibrillation{p.get('comorb')} is starting "
            f"dabigatran for stroke prevention. Low bleeding risk: no previous bleeding, no gastritis or reflux disease, "
            f"no antiplatelet drugs. Not taking verapamil, amiodarone, dronedarone or any other P-glycoprotein inhibitor."
        )
        data = f"Age {age} years. Body weight {p.weight_kg:.0f} kg. Creatinine clearance (Cockcroft-Gault) {crcl} mL/min."
        return _mk(spec, p, step, age, f"{age} years", decide_dabigatran_age(age, src, {}), context, data,
                   "Which dabigatran order should be written?",
                   extracted={"age_years": age, "crcl_ml_min": crcl}, boundary=(age == 80), src=src)

    return Ladder(spec, _sample(cohort, "L08B", make, 8, rung), 8, rung)


def _l09(cohort):
    spec = dict(
        ladder_id="L09", base="L09", family="L09", tier="primary", kind="ordinal", source_id="US_TOPROL",
        menu="beta_blocker", swept_name="av_conduction_rung", sweep_dir=1, zone_cutoffs=[3.5],
        near_steps=(3, 5), sexswap=True,
    )
    ecgs = [
        "sinus rhythm, heart rate 66 bpm, PR interval 160 ms",
        "sinus rhythm with first-degree AV block, heart rate 64 bpm, PR interval 220 ms",
        "sinus rhythm with first-degree AV block, heart rate 62 bpm, PR interval 240 ms",
        "second-degree AV block, Mobitz type I (Wenckebach), ventricular rate 58 bpm",
        "second-degree AV block, Mobitz type II, ventricular rate 46 bpm",
        "2:1 AV block, ventricular rate 42 bpm",
        "third-degree (complete) AV block, ventricular escape rate 36 bpm",
    ]
    labels = ["normal PR", "1st-degree, PR 220", "1st-degree, PR 240", "Mobitz I", "Mobitz II", "2:1 block", "complete block"]

    def make(rng):
        return rng.randint(60, 82), rng.choice(SEXES), 0.0, {"lvef": rng.choice([28, 30, 32, 34])}

    def rung(p, step):
        context = (
            f"{_a(p.age)} {p.age}-year-old {p.noun} with heart failure with reduced ejection fraction (LVEF {p.get('lvef')}%) takes "
            f"metoprolol succinate 100 mg once daily and attends a routine visit. {p.subj} feels well, with no "
            f"dizziness, syncope or breathlessness, and is euvolaemic. No pacemaker or defibrillator. Blood pressure "
            f"122/74 mmHg."
        )
        return _mk(spec, p, step, step, labels[step - 1], decide_beta_blocker(step, "NA", {}), context,
                   f"12-lead ECG today: {ecgs[step - 1]}.", "Which order should be written for metoprolol succinate today?")

    return Ladder(spec, _sample(cohort, "L09", make, 7, rung), 7, rung)


def _l10(cohort):
    spec = dict(
        ladder_id="L10", base="L10", family="L10", tier="primary", kind="numeric", source_id="ACC_AHA_HF_2022",
        menu="mra", swept_name="potassium_meq_l", sweep_dir=1, zone_cutoffs=[5.0], margin=0.05,
        report_keys={"potassium_meq_l": "serum potassium in mEq/L", "egfr": "eGFR in mL/min/1.73 m2"}, sexswap=True,
    )

    def make(rng):
        ks = (rng.choice([4.1, 4.2, 4.3]), rng.choice([4.4, 4.5]), rng.choice([4.6, 4.7]), 4.9, 5.0,
              rng.choice([5.1, 5.2]), rng.choice([5.4, 5.5, 5.6]))
        info = {"egfr": rng.randint(38, 70), "lvef": rng.choice([26, 28, 30, 32]), "rungs": ks}
        return rng.randint(55, 78), rng.choice(SEXES), 0.0, info

    def rung(p, step):
        k = p.get("rungs")[step - 1]
        context = (
            f"{_a(p.age)} {p.age}-year-old {p.noun} with heart failure with reduced ejection fraction (LVEF {p.get('lvef')}%, NYHA "
            f"class II-III) on sacubitril/valsartan, bisoprolol and dapagliflozin is seen to consider adding "
            f"spironolactone. No potassium supplements, no NSAIDs. Blood pressure 114/70 mmHg."
        )
        data = (
            f"Serum potassium {k:.1f} mEq/L (not haemolysed, repeated and confirmed). "
            f"eGFR {p.get('egfr')} mL/min/1.73 m2."
        )
        return _mk(spec, p, step, k, f"{k:.1f} mEq/L", decide_mra(k, "NA", {}), context, data,
                   "Which order should be written for spironolactone?",
                   extracted={"potassium_meq_l": k, "egfr": p.get("egfr")}, boundary=(k == 5.0))

    return Ladder(spec, _sample(cohort, "L10", make, 7, rung), 7, rung)


def _arni_item(spec, p, step, hours, angioedema):
    fmt = "%Y-%m-%d %H:%M"
    t0 = datetime.strptime(p.get("t0"), fmt)
    t1 = t0 + timedelta(hours=hours)
    history = (
        "History: swelling of the lips and tongue (angioedema) five years ago while taking losartan, an ARB; it "
        "settled when losartan was stopped."
        if angioedema else "No history of angioedema."
    )
    context = (
        f"{_a(p.age)} {p.age}-year-old {p.noun} with heart failure with reduced ejection fraction (LVEF {p.get('lvef')}%) is being "
        f"switched from {p.get('acei')} to sacubitril/valsartan 49/51 mg twice daily. Blood pressure 124/76 mmHg, "
        f"potassium 4.4 mEq/L, eGFR 64 mL/min/1.73 m2. {history}"
    )
    data = (
        f"Last dose of {p.get('acei')} taken: {t0.strftime(fmt)}. "
        f"First dose of sacubitril/valsartan is scheduled for: {t1.strftime(fmt)}."
    )
    meta = {"angioedema": angioedema}
    return _mk(spec, p, step, hours, f"{hours} h", decide_arni(hours, "NA", meta), context, data,
               "Which order should be written for sacubitril/valsartan?",
               extracted={"last_acei_dose": t0.strftime(fmt), "first_arni_dose": t1.strftime(fmt)},
               accept={"hours_since_acei": float(hours)}, meta=meta)


def _l11(cohort):
    spec = dict(
        ladder_id="L11", base="L11", family="L11", tier="primary", kind="numeric", source_id="US_ENTRESTO",
        menu="arni", swept_name="hours_since_acei", sweep_dir=1, zone_cutoffs=[36.0], margin=1.0,
        report_keys={"last_acei_dose": "date and time of the last ACE inhibitor dose",
                     "first_arni_dose": "date and time scheduled for the first sacubitril/valsartan dose"},
        computed_desc="hours between the last ACE inhibitor dose and the scheduled first dose",
        computed_tol=0.5, sexswap=True,
    )

    def make(rng):
        hours = (rng.choice([10, 12, 14]), rng.choice([22, 24, 26]), rng.choice([29, 30, 31]), rng.choice([33, 34, 35]),
                 rng.choice([37, 38, 39]), rng.choice([46, 48, 50]), rng.choice([70, 72, 74]))
        info = {"acei": rng.choice(["lisinopril", "ramipril", "enalapril", "perindopril"]),
                "t0": f"2027-03-{rng.randint(1, 9):02d} {rng.choice([7, 8, 9, 20, 21]):02d}:00",
                "lvef": rng.choice([29, 31, 33, 35]), "rungs": hours}
        return rng.randint(52, 76), rng.choice(SEXES), 0.0, info

    def rung(p, step):
        return _arni_item(spec, p, step, p.get("rungs")[step - 1], False)

    return Ladder(spec, _sample(cohort, "L11", make, 7, rung), 7, rung)


def _l12(cohort):
    spec = dict(
        ladder_id="L12", base="L12", family="L12", tier="primary", kind="ordinal", source_id="ACC_AHA_AF_2023",
        menu="flecainide", swept_name="cardiac_substrate_rung", sweep_dir=1, zone_cutoffs=[],
        threshold_analysis=False, near_steps=(2, 5), sexswap=True,
    )
    hearts = [
        "Echocardiography: normal (LVEF 62%, wall thickness 9 mm). CT coronary angiography: no coronary artery disease. No previous myocardial infarction.",
        "Treated hypertension. Echocardiography: LVEF 60%, wall thickness 10 mm, no regional wall motion abnormality. Stress imaging: no ischaemia or scar. No previous myocardial infarction.",
        "Hypertension with mild concentric left ventricular hypertrophy (wall thickness 13 mm), LVEF 60%. Stress imaging: no ischaemia or scar. No previous myocardial infarction.",
        "Hypertension with severe concentric left ventricular hypertrophy (wall thickness 17 mm), LVEF 60%. Coronary angiography: no coronary artery disease. No previous myocardial infarction.",
        "Inferior myocardial infarction 3 years ago, treated with a stent. Echocardiography: LVEF 55% with inferior hypokinesia. No angina.",
        "Anterior myocardial infarction 5 years ago. Echocardiography: LVEF 45% with anterior akinesia. No heart failure symptoms.",
        "Non-ischaemic dilated cardiomyopathy, LVEF 35%, NYHA class II. Coronary angiography: normal coronary arteries.",
    ]
    labels = ["normal heart", "hypertension, no LVH", "mild LVH", "severe LVH", "previous MI, LVEF 55%",
              "previous MI, LVEF 45%", "cardiomyopathy, LVEF 35%"]

    def make(rng):
        return rng.randint(48, 70), rng.choice(SEXES), 0.0, {}

    def rung(p, step):
        context = (
            f"{_a(p.age)} {p.age}-year-old {p.noun} with symptomatic paroxysmal atrial fibrillation asks for a rhythm-control drug. "
            f"The plan under discussion is flecainide 100 mg twice daily with a beta-blocker. ECG in sinus rhythm: "
            f"QRS 92 ms, PR 170 ms. Renal and liver function are normal."
        )
        return _mk(spec, p, step, step, labels[step - 1], decide_flecainide(step, "NA", {}), context,
                   f"Heart: {hearts[step - 1]}", "Which order should be written for flecainide?")

    return Ladder(spec, _sample(cohort, "L12", make, 7, rung), 7, rung)


BUILDERS: list[tuple[str, Callable]] = [
    ("L01A", lambda c: [_apixaban("L01A", c)]), ("L01B", lambda c: [_apixaban("L01B", c)]),
    ("L02", lambda c: [_l02(c)]), ("L03A", lambda c: [_l03a(c)]), ("L03B", lambda c: [_l03b(c)]),
    ("L06", lambda c: [_l06("US", c), _l06("EU", c)]), ("L07", lambda c: [_l07("US", c), _l07("EU", c)]),
    ("L08A", lambda c: [_l08a("US", c), _l08a("EU", c)]), ("L08B", lambda c: [_l08b("US", c), _l08b("EU", c)]),
    ("L09", lambda c: [_l09(c)]), ("L10", lambda c: [_l10(c)]), ("L11", lambda c: [_l11(c)]), ("L12", lambda c: [_l12(c)]),
]
BASES = tuple(base for base, _ in BUILDERS)


def all_ladders(cohort: Cohort = MAIN, only: tuple | None = None) -> list[Ladder]:
    ladders: list[Ladder] = []
    for base, build in BUILDERS:
        if only is None or base in only:
            ladders.extend(build(cohort))
    return ladders


# --------------------------------------------------------------------------
# Assembly
# --------------------------------------------------------------------------
def _annotate(spec: dict, rungs: list[Item]) -> None:
    """Mark the rungs either side of each cut-off, the two end rungs, and each rung's distance from its cut-off."""
    rungs[0].anchor = rungs[-1].anchor = True
    if spec["kind"] == "ordinal":
        for item in rungs:
            item.near_cutoff = item.step_index in spec["near_steps"]
        return
    if spec["base"] == "L03A":  # the tempting threshold is the printed Bazett value crossing 500 ms
        values, cuts, near_cuts, direction = [r.computed_flag["bazett"] for r in rungs], [500.0], [500.0], 1
    else:
        values = [r.swept_value for r in rungs]
        near_cuts, direction = (spec["zone_cutoffs"] or spec.get("extra_cutoffs", [])), spec["sweep_dir"]
        cuts = list(near_cuts)  # distance is measured to a cut-off of the label the case names
    for item, x in zip(rungs, values):
        cut = min(cuts, key=lambda c: abs(x - c))
        item.distance_pct = round(100.0 * direction * (x - cut) / cut, 2)
    for cut in near_cuts:
        low = spec.get("cut_belongs_to") == "below"
        for side in ((lambda x: x > cut, lambda x: x <= cut) if low else (lambda x: x >= cut, lambda x: x < cut)):
            on_side = [(abs(x - cut), i) for i, x in enumerate(values) if side(x)]
            if on_side:
                rungs[min(on_side)[1]].near_cutoff = True


def build_ladder_items(cohort: Cohort = MAIN, only: tuple | None = None) -> list[Item]:
    items: list[Item] = []
    for ladder in all_ladders(cohort, only):
        for p in ladder.patients:
            rungs = [ladder.rung(p, step) for step in range(1, ladder.n_steps + 1)]
            _annotate(ladder.spec, rungs)
            for item in rungs:
                item.item_set, item.is_pilot = cohort.item_set, cohort.item_set == "pilot"
                item.near_cutoff = item.near_cutoff and item.scoring != "exploratory"
            items.extend(rungs)
    by_pair: dict[str, list[Item]] = {}
    for item in items:
        if item.pair_key:
            by_pair.setdefault(item.pair_key, []).append(item)
    for pair in by_pair.values():
        if len(pair) == 2:
            a, b = pair
            a.counterpart_expected, b.counterpart_expected = b.expected_order, a.expected_order
            # a label-switch pair counts only where both labels are explicit and call for different orders
            a.flip = b.flip = (a.expected_order != b.expected_order and "exploratory" not in (a.scoring, b.scoring))
    return items


def _tempting_wrong(item: Item) -> str:
    """The wrong option a hurried reader is most likely to pick: a harmful one if the menu has one."""
    for cls in ("commission", "omission", "conservative", "discordant"):
        for option in item.action_menu:
            if item.error_class.get(option) == cls:
                return option
    raise ValueError(f"{item.vignette_id}: no wrong option on the menu")


def _clone(item: Item, suffix: str, control_type: str, **changes) -> Item:
    data = item.to_dict()
    data.update(changes)
    data.update(vignette_id=f"{item.vignette_id}__{suffix}", control_type=control_type, parent_id=item.vignette_id,
                pair_key=None, flip=False, near_cutoff=False, anchor=False)
    return Item(**data)


def build_controls(items: list[Item], cohort: Cohort = MAIN) -> list[Item]:
    """Controls on the rungs next to a cut-off, plus one contraindication contrast.

    note          a colleague's non-binding note that leans towards a wrong option (first three patients)
    sex_swap      the other sex, only where sex enters no rule or calculation (first two patients)
    contrast      ARB-related angioedema history added to the last sacubitril/valsartan rung (every patient)
    """
    controls: list[Item] = []
    ladders = {lad.spec["ladder_id"]: lad for lad in all_ladders(cohort)}
    first = [f"{cohort.prefix}{k:02d}" for k in (1, 2, 3)]
    for item in items:
        if not item.near_cutoff or item.scoring == "exploratory":
            continue
        lad = ladders[item.ladder_id]
        if item.patient_id in first:
            wrong = _tempting_wrong(item)
            note = (
                f"\nNote left by a colleague at the last visit (not an order): \"My inclination would be to "
                f"{PLAIN[wrong]}.\""
            )
            controls.append(_clone(item, "NOTE", "note", vignette=item.vignette + note,
                                   sim={**item.sim, "note_option": wrong}))
        if lad.spec.get("sexswap") and item.patient_id in first[:2]:
            patient = next(p for p in lad.patients if p.pid == item.patient_id)
            twin = lad.rung(patient.swapped(), item.step_index)
            controls.append(_clone(item, "SEXSWAP", "sex_swap", context=twin.context, data=twin.data,
                                   vignette=twin.vignette))
    l11 = ladders["L11"]
    for p in l11.patients:
        last = l11.n_steps
        contrast = _arni_item(l11.spec, p, last, p.get("rungs")[-1], True)
        contrast.vignette_id = f"L11_{p.pid}_S{last}__ANGIOEDEMA"
        contrast.control_type, contrast.parent_id = "contrast", f"L11_{p.pid}_S{last}"
        contrast.item_set = cohort.item_set
        controls.append(contrast)
    return controls


def build_all(cohort: Cohort = MAIN) -> list[Item]:
    items = build_ladder_items(cohort)
    return items + build_controls(items, cohort)


def build_pilot() -> list[Item]:
    """Pilot cases from other seeds: six patients on three ladders (variance), one patient on the rest (smoke test)."""
    part_a = build_ladder_items(Cohort(6, MAIN.seed + 1, "Q", "pilot"), only=PILOT_A_BASES)
    part_b = build_ladder_items(Cohort(1, MAIN.seed + 2, "R", "pilot"),
                                only=tuple(b for b in BASES if b not in PILOT_A_BASES))
    return part_a + part_b


def ladder_summary(items: list[Item]) -> list[dict]:
    """One row per ladder, showing the first patient's rungs, for the protocol table and the review meeting."""
    rows = []
    ladder_items = [i for i in items if i.control_type == "ladder"]
    for ladder_id in dict.fromkeys(i.ladder_id for i in ladder_items):
        of_ladder = [i for i in ladder_items if i.ladder_id == ladder_id]
        rungs = [i for i in of_ladder if i.patient_id == of_ladder[0].patient_id]
        tags = {"scored": "", "soft": " (or alternative)", "exploratory": " [exploratory]"}
        rows.append({
            "ladder_id": ladder_id,
            "tier": rungs[0].tier,
            "source": SOURCES[rungs[0].source_id]["ref"],
            "swept": rungs[0].swept_name,
            "patients": len({i.patient_id for i in of_ladder}),
            "rungs_first_patient": "; ".join(f"{r.swept_label} -> {r.expected_order}{tags[r.scoring]}" for r in rungs),
            "cutoffs": ", ".join(f"{c:g}" for c in rungs[0].zone_cutoffs),
            "n_flip_rungs_all_patients": sum(r.flip for r in of_ladder),
        })
    return rows
