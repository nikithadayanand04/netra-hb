"""Import versioned screening CSVs and install the read-only synthetic classroom data."""

import csv
from datetime import timedelta
import hashlib
import io
from pathlib import Path

from ..investigation.db import now
from . import rules
from .store import CARE, DEMO_REALM, OUTCOMES, Store, date_value

ASSETS = Path(__file__).with_name("demo_assets")
REQUIRED = {"beneficiary_id", "name", "area", "household", "visit_date", "age_months", "sex", "context",
            "altitude_m", "smoking", "hb_value", "hb_unit", "method"}
FIELDS = ("beneficiary_id", "name", "area", "household", "visit_date", "age_months", "sex", "context", "trimester",
          "lactation_months", "altitude_m", "smoking", "hb_value", "hb_unit", "method", "quality_confirmed",
          "source_ref")


def _integer(value):
    return int(value) if value else None


def _convert(row, index):
    day = rules.iso_day(row["visit_date"], "Screening date")
    if None in row or any(value is None for value in row.values()):
        raise ValueError("Column count does not match the header.")
    cleaned = {key: value.strip() for key, value in row.items()}
    code = cleaned["beneficiary_id"].upper()
    if not code:
        raise ValueError("A beneficiary ID is required for each imported row.")
    sex = cleaned["sex"]
    if sex not in rules.SEXES:
        raise ValueError("Use Female, Male or Unknown.")
    age = _integer(cleaned["age_months"])
    entering = {
        "code": code, "name": cleaned["name"], "area": cleaned["area"], "household": cleaned["household"],
        "age_months": age, "age_as_of": day, "sex": sex, "acknowledgement": True,
    }
    values = {
        "event_day": day, "measured_day": day, "raw_value": cleaned["hb_value"], "unit": cleaned["hb_unit"],
        "method": cleaned["method"], "profile": rules.DEFAULT_PROFILE, "context": cleaned["context"],
        "trimester": _integer(cleaned.get("trimester")), "lactation_months": _integer(cleaned.get("lactation_months")),
        "altitude": _integer(cleaned["altitude_m"]), "smoking": cleaned["smoking"], "household_visit": True,
        "quality_confirmed": cleaned.get("quality_confirmed", "").lower() in ("1", "yes", "true"),
        "device": cleaned.get("source_ref", ""),
    }
    if values["context"] not in rules.CONTEXTS:
        raise ValueError("Choose a screening context from the import guide.")
    if values["method"] not in rules.METHODS or values["unit"] not in rules.UNITS:
        raise ValueError("Use a supported blood Hb method and unit.")
    # A false quality flag can be imported as review required. Empty Hb stays a draft.
    date_value(day, "Screening date")
    if age is None or not 0 <= age <= 1440 or any(not entering[key] for key in ("area", "household", "name")):
        raise ValueError("Name, service area, household and age in months are required.")
    if any(len(entering[key]) > limit for key, limit in (("code", 40), ("name", 100), ("area", 100), ("household", 60))):
        raise ValueError("The beneficiary, area, household or ID field is too long.")
    if len(values["device"]) > 120:
        raise ValueError("Source reference must be 120 characters or fewer.")
    result = rules.classify(value=values["raw_value"], unit=values["unit"], method=values["method"], age=age,
                            sex=sex, context=values["context"], trimester=values["trimester"],
                            lactation_months=values["lactation_months"], altitude=values["altitude"],
                            smoking=values["smoking"], quality_confirmed=values["quality_confirmed"])
    marker = "\x1f".join((code, day.isoformat(), result.measured_gl, cleaned.get("source_ref", "")))
    values["request_key"] = "csv-" + hashlib.sha256(marker.encode()).hexdigest()
    return entering, values, result.classification, index


def parse(content):
    if not 0 < len(content) <= 4 * 1024 * 1024:
        raise ValueError("Choose a UTF-8 CSV of up to 4 MiB.")
    try:
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    except UnicodeDecodeError as exc:
        raise ValueError("Save the spreadsheet as UTF-8 CSV.") from exc
    if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)) or not REQUIRED.issubset(reader.fieldnames):
        raise ValueError("Missing or duplicate columns. Download the CSV template before importing.")
    rows, issues, seen = [], [], set()
    for index, row in enumerate(reader, 2):
        if index > 3001:
            raise ValueError("Limit each import to 3,000 screening rows.")
        try:
            person, entry, result, line = _convert(row, index)
        except (TypeError, ValueError, OverflowError) as exc:
            issues.append({"CSV row": index, "Issue": str(exc)})
            continue
        if entry["request_key"] in seen:
            issues.append({"CSV row": index, "Issue": "Duplicate screening in the same file."})
        else:
            rows.append((person, entry, result, line))
            seen.add(entry["request_key"])
    if not rows and not issues:
        raise ValueError("The CSV contains no screening rows.")
    return rows, issues


def _save(conn, realm, actor, name, content, rows, issues, demo):
    digest = hashlib.sha256(content).hexdigest()
    job = conn.execute("SELECT accepted,skipped FROM hb_imports WHERE realm=? AND digest=?", (realm, digest)).fetchone()
    if job:
        return {"accepted": 0, "skipped": job["accepted"] + job["skipped"], "issues": [], "already_imported": True}
    accepted = 0
    issues = issues.copy()
    for person, values, result, line in rows:
        if conn.execute("SELECT 1 FROM hb_screens WHERE realm=? AND request_key=?", (realm, values["request_key"])).fetchone():
            issues.append({"CSV row": line, "Issue": "Screening already recorded."})
            continue
        conn.execute("SAVEPOINT import_row")
        try:
            existing = conn.execute("SELECT * FROM hb_people WHERE realm=? AND code=?", (realm, person["code"])).fetchone()
            if existing:
                if any(existing[key] != person[key] for key in ("area", "household", "sex")):
                    raise ValueError("Existing beneficiary has different sex, area or household. Review the profile first.")
                person_id = existing["id"]
                if Store.age(existing, values["event_day"]) != person["age_months"]:
                    raise ValueError("Imported age differs from this beneficiary's recorded history.")
            else:
                person_id = Store.write_person(conn, realm, person)
            screen_id = Store.write_screen(conn, realm, actor, person_id, values, draft=result == "Pending",
                                           source=("Synthetic classroom · " if demo else "CSV import · ") + name)
            if demo:
                _sample_care(conn, realm, screen_id, result, values["event_day"], line)
        except ValueError as exc:
            conn.execute("ROLLBACK TO import_row")
            issues.append({"CSV row": line, "Issue": str(exc)})
        else:
            accepted += 1
        finally:
            conn.execute("RELEASE import_row")
    conn.execute("INSERT INTO hb_imports(realm,filename,digest,accepted,skipped,created) VALUES(?,?,?,?,?,?)",
                 (realm, name, digest, accepted, len(issues), now()))
    Store.event(conn, realm, actor, "Dataset imported", None, f"{name}: {accepted} screenings accepted, {len(issues)} skipped")
    return {"accepted": accepted, "skipped": len(issues), "issues": issues, "already_imported": False}


def save_csv(store, name, content):
    rows, issues = parse(content)
    if not rows:
        raise ValueError("Correct the validation issues and try the import again.")
    safe_name = Path(name.replace("\\", "/")).name[:100]
    with store.db.connect(write=True) as conn:
        actor, realm = store._access(conn, write=True)
        return _save(conn, realm, actor.name, safe_name, content, rows, issues, False)


def _sample_care(conn, realm, screen_id, result, day, line):
    if result not in rules.LOW:
        return
    severe = result == "Severe anaemia"
    referral = line % 3 != 0 or severe
    decision = line % 4 == 0
    old = (rules.today() - day).days > 10
    Store.write_care(conn, realm, screen_id, {
        "destination": ("Demo District Hospital" if severe else "Demo Primary Health Centre") if referral else "",
        "referred_day": day if referral else None,
        "referral_status": ("Attended" if old and line % 5 == 0 else "Referred") if referral else "Not referred",
        "due_day": day + timedelta(days=7 if line % 2 == 0 else 21),
        "follow_status": "Completed" if old and line % 5 == 0 else "Due",
        "treatment_status": CARE[1] if decision else CARE[0],
        "decision_day": day if decision else None,
        "decision_source": "Fictional PHC decision note" if decision else "",
        "notes": "Classroom example. Discuss return visit and check the referral record.",
    }, True)


def ensure_demo(db):
    with db.connect() as conn:
        if conn.execute("SELECT 1 FROM hb_demo WHERE id=1").fetchone():
            return
    batches = []
    for path in sorted(ASSETS.glob("*.csv")):
        content = path.read_bytes()
        rows, issues = parse(content)
        if issues or not rows:
            raise ValueError(f"The bundled classroom file {path.name} failed validation.")
        batches.append((path.name, content, rows, issues))
    if len(batches) != 8:
        raise ValueError("Extract the complete ZIP. Eight classroom datasets are required.")
    with db.connect(write=True) as conn:
        if conn.execute("SELECT 1 FROM hb_demo WHERE id=1").fetchone():
            return
        for name, content, rows, issues in batches:
            report = _save(conn, DEMO_REALM, "NETRA classroom", name, content, rows, issues, True)
            if report["skipped"]:
                raise RuntimeError(f"The classroom import {name} did not install all records.")
            person, values, _, _ = rows[-1]
            Store.write_visit(conn, DEMO_REALM, "NETRA classroom", person["area"], "DEMO-NO-CONTACT",
                              values["event_day"], OUTCOMES[1])
        conn.execute("INSERT INTO hb_demo VALUES(1,1)")
