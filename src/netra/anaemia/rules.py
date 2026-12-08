"""Blood Hb classification and source-bound next steps. Values use Decimal in g/L."""

from dataclasses import asdict, dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

INDIA = ZoneInfo("Asia/Kolkata")
DEFAULT_PROFILE = "amb-2026"
RULE_REVISION = "2026-12-01.1"
WHO = "https://www.who.int/publications/i/item/9789240088542"
AMB = "https://www.nhm.gov.in/New-Update-2025-26/Nutrition/AMB-guidelines/AMB-Abhiyaan-Guidelines.pdf"
AMB_PROGRAM = "https://ambabhiyaan.mohfw.gov.in/"
WHO_EDUCATION = "https://www.who.int/news-room/fact-sheets/detail/anaemia"
CLASSES = ("No anaemia on this test", "Mild anaemia", "Moderate anaemia", "Severe anaemia", "Needs review", "Pending")
LOW = frozenset(CLASSES[1:4])
METHODS = ("Capillary blood Hb", "Venous laboratory Hb", "Unknown / verify method")
SEXES = ("Female", "Male", "Unknown")
CONTEXTS = ("Not pregnant / not early lactation", "Pregnant", "Early lactation", "Not applicable", "Unknown")
UNITS = ("g/dL", "g/L")


@lru_cache(maxsize=1)
def config():
    return json.loads(Path(__file__).with_name("guidance.json").read_text(encoding="utf-8"))


def today():
    return datetime.now(INDIA).date()


def iso_day(value, name):
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must be a valid date in YYYY-MM-DD format.") from error


def elapsed_months(start, end):
    return (end.year - start.year) * 12 + end.month - start.month - (end.day < start.day)


def hb_value(value, unit):
    if unit not in UNITS:
        raise ValueError("Choose the unit printed on the device or lab report.")
    raw = str(value).strip()
    if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,3})?", raw):
        raise ValueError("Enter the displayed Hb number, using a dot for decimals.")
    try:
        measured = Decimal(raw) * (10 if unit == "g/dL" else 1)
    except InvalidOperation as error:
        raise ValueError("Enter a valid Hb number.") from error
    if not Decimal("10") <= measured <= Decimal("250"):
        raise ValueError("Recheck the test value and unit. This entry is outside the app's data-entry range (1–25 g/dL). Contact the care team if the value is real.")
    return measured


def group(age, sex, context, trimester, lactation_months, profile):
    if age is None:
        raise ValueError("Record age or date of birth for the day of this test.")
    if type(age) is not int or not 6 <= age < 66 * 12:
        raise ValueError("This profile covers ages 6 months to 65 years. Ask the care team to interpret the result.")
    if sex not in SEXES or context not in CONTEXTS:
        raise ValueError("Check the recorded beneficiary context.")
    if context in ("Pregnant", "Early lactation"):
        if sex != "Female" or age < 180:
            raise ValueError("This pregnancy or lactation context needs clinician review.")
        if context == "Pregnant":
            if type(trimester) is not int or trimester not in (1, 2, 3):
                raise ValueError("Confirm the trimester with the care team or antenatal record.")
            return f"Pregnancy, trimester {trimester}"
        if not profile["lactation"] or type(lactation_months) is not int or not 0 <= lactation_months <= 6:
            raise ValueError("Early lactation needs the AMB profile and a recorded month from 0 to 6.")
        return "Early lactation 0–6 months"
    if age < 24:
        return "Child 6–23 months"
    if age < 60:
        return "Child 24–59 months"
    if age < 144:
        return "Child 5–11 years"
    if (sex == "Female" and context != CONTEXTS[0]) or (sex == "Unknown" and age >= 144):
        raise ValueError("Confirm sex and pregnancy status needed by the screening guideline.")
    if age < 180:
        return "Adolescent 12–14 years"
    return ("Non-pregnant female 15–65 years" if sex == "Female" else "Male 15–65 years")


@dataclass(frozen=True)
class Result:
    classification: str
    guideline_id: str
    guideline: str
    source: str
    reference: str
    group: str = ""
    measured_gl: str = ""
    adjusted_gl: str = ""
    threshold_gl: int | None = None
    correction_gl: int | None = None
    reason: str = ""
    revision: str = RULE_REVISION

    @property
    def action(self):
        if self.classification == "Severe anaemia":
            return "Urgent facility review"
        if self.classification in LOW:
            return "Contact the ANM or PHC team"
        if self.classification in ("Pending", "Needs review"):
            return "Verify result or context with the care team"
        return "Discuss the result and continue usual follow-up"

    def export(self):
        return asdict(self) | {"action": self.action}


def classify(*, value, unit, method, age, sex, context, trimester=None, lactation_months=None, altitude=None,
             smoking="Unknown", profile_id=DEFAULT_PROFILE, quality_confirmed=True):
    profiles = config()["profiles"]
    if profile_id not in profiles:
        raise ValueError("Select a supported guideline version.")
    selected = profiles[profile_id]
    base = (profile_id, selected["label"], selected["source"], selected["reference"])
    if value is None or str(value).strip() == "":
        return Result("Pending", *base, reason="An actual blood Hb result has not been entered.")
    measured = hb_value(value, unit)
    try:
        category = group(age, sex, context, trimester, lactation_months, selected)
        if method not in METHODS[:2]:
            raise ValueError("Confirm whether the result came from capillary blood or a venous lab test.")
        if quality_confirmed is not True:
            raise ValueError("Verify the test and its units with the care team before interpretation.")
        if type(altitude) is not int or not 0 <= altitude < 5000:
            raise ValueError("Record the residence elevation (0–4,999 m), or ask the care team to review.")
        if smoking not in config()["smoking_gl"]:
            raise ValueError("Confirm cigarette smoking status for the Hb adjustment.")
    except ValueError as exc:
        return Result("Needs review", *base, measured_gl=str(measured), reason=str(exc))
    correction = config()["altitude_bins_gl"][altitude // 500] + config()["smoking_gl"][smoking]
    adjusted = measured - correction
    cutoff, mild, moderate = config()["thresholds_gl"][category]
    grade = 0 if adjusted >= cutoff else 1 if adjusted >= mild else 2 if adjusted >= moderate else 3
    return Result(CLASSES[grade], *base, category, str(measured), str(adjusted), cutoff, correction)
