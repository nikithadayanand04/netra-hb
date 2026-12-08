"""Permission-checked anaemia visit, beneficiary, screening and care records."""

from dataclasses import dataclass
from datetime import timedelta
import json
import sqlite3
from uuid import uuid4

from ..investigation.db import now
from . import rules

DEMO_REALM = "demo"
OUTCOMES = ("Contact made", "No one home", "Visit declined")
REFERRALS = ("Not referred", "Referred", "Attended", "Closed")
FOLLOW = ("Not planned", "Due", "Contacted", "Completed")
CARE = ("Not documented", "Clinician confirmed treatment required", "Treatment started", "Treatment completed")


def text(value, label, limit, required=False):
    value = str(value or "").strip()
    if (required and not value) or len(value) > limit:
        raise ValueError(f"Enter {label.lower()} ({'1' if required else 'up to '}{'–' if required else ''}{limit} characters).")
    return value


def date_value(value, label, *, future=False):
    result = rules.iso_day(value, label)
    if result.year < 1900 or (not future and result > rules.today()):
        raise ValueError(f"Check {label.lower()}.")
    return result


@dataclass(frozen=True)
class Filter:
    start: str | None = None
    end: str | None = None
    area: str | None = None
    classification: str | None = None
    status: str | None = None
    age_group: str | None = None
    query: str = ""
    follow: str | None = None
    referral: str | None = None


JOINS = """FROM hb_screens s JOIN hb_people p ON p.realm=s.realm AND p.id=s.person_id
    LEFT JOIN hb_care c ON c.realm=s.realm AND c.screen_id=s.id"""
COLUMNS = """s.*,p.code,p.name,p.household,
    c.destination,c.referred_day,c.referral_status,c.due_day,c.follow_status,
    c.treatment_status,c.decision_day,c.decision_source,c.notes AS care_notes"""
AGE_SQL = """CASE WHEN json_extract(s.context,'$.age') < 60 THEN 'Under 5'
    WHEN json_extract(s.context,'$.age') < 144 THEN '5–11'
    WHEN json_extract(s.context,'$.age') < 228 THEN '12–18'
    WHEN json_extract(s.context,'$.age') >= 228 THEN '19 and older' ELSE 'Unknown' END"""
AGES = ("Under 5", "5–11", "12–18", "19 and older", "Unknown")


class Store:
    def __init__(self, db, token, demo):
        self.db, self.token, self.demo = db, token, bool(demo)

    def _access(self, conn, write=False):
        actor = self.db.actor(conn, self.token, write=write)
        if self.demo and write:
            raise PermissionError("Switch to My records to add or change a record.")
        return actor, DEMO_REALM if self.demo else f"worker:{actor.id}"

    @staticmethod
    def event(conn, realm, actor, action, identifier, details=""):
        conn.execute("INSERT INTO hb_events(realm,actor,action,object_id,details,created) VALUES(?,?,?,?,?,?)",
                     (realm, actor, action, identifier, details, now()))

    @staticmethod
    def _one(conn, table, realm, identifier):
        row = conn.execute(f"SELECT * FROM {table} WHERE realm=? AND id=?", (realm, identifier)).fetchone()
        if row is None:
            raise PermissionError("That record is unavailable in this workspace.")
        return dict(row)

    @staticmethod
    def write_person(conn, realm, data, identifier=None):
        name = text(data.get("name"), "Name or identifier", 100, True)
        code = text(data.get("code") or "HB-" + uuid4().hex[:10].upper(), "Beneficiary ID", 40, True).upper()
        area = text(data.get("area"), "Village or service area", 100, True)
        household = text(data.get("household"), "Household code", 60, True).upper()
        sex = data.get("sex")
        if sex not in rules.SEXES:
            raise ValueError("Choose the recorded sex or Unknown.")
        if not data.get("acknowledgement"):
            raise ValueError("Confirm permission to record the information before saving.")
        dob = date_value(data["dob"], "Date of birth") if data.get("dob") else None
        age_as_of = date_value(data.get("age_as_of") or rules.today(), "Age reference date")
        age = data.get("age_months")
        if not dob and (type(age) is not int or not 0 <= age <= 1440):
            raise ValueError("Record date of birth or estimated age in months.")
        if dob and dob > age_as_of:
            raise ValueError("Date of birth is after the age reference date.")
        if dob:
            age = None
        duplicate = conn.execute(
            """SELECT id,code FROM hb_people WHERE realm=? AND (? IS NULL OR id!=?)
               AND lower(name)=lower(?) AND lower(area)=lower(?) AND household=?
               AND ((dob=? AND ? IS NOT NULL) OR (dob IS NULL AND ? IS NULL AND age_months=?))""",
            (realm, identifier, identifier, name, area, household, dob, dob, dob, age),
        ).fetchone()
        if duplicate:
            raise ValueError(f'Possible duplicate beneficiary. Open {duplicate["code"]} to check.')
        fields = (code, name, area, household, dob, age, age_as_of, sex, 1)
        try:
            if identifier:
                Store._one(conn, "hb_people", realm, identifier)
                conn.execute("""UPDATE hb_people SET code=?,name=?,area=?,household=?,dob=?,age_months=?,
                               age_as_of=?,sex=?,acknowledgement=? WHERE realm=? AND id=?""", (*fields, realm, identifier))
                return identifier
            return conn.execute("""INSERT INTO hb_people(code,name,area,household,dob,age_months,age_as_of,sex,
                                   acknowledgement,realm,created) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                                (*fields, realm, now())).lastrowid
        except sqlite3.IntegrityError as exc:
            raise ValueError("A beneficiary with this ID already exists.") from exc

    def save_person(self, data, identifier=None):
        with self.db.connect(write=True) as conn:
            actor, realm = self._access(conn, write=True)
            saved = self.write_person(conn, realm, data, identifier)
            self.event(conn, realm, actor.name, "Beneficiary edited" if identifier else "Beneficiary registered", saved)
            return saved

    def people(self, query="", area=None):
        with self.db.connect() as conn:
            _, realm = self._access(conn)
            return [dict(row) for row in conn.execute(
                """SELECT * FROM hb_people WHERE realm=? AND (? IS NULL OR area=?)
                   AND (?='' OR instr(lower(name || ' ' || code || ' ' || household), lower(?))>0)
                   ORDER BY code LIMIT 500""", (realm, area, area, query, query))]

    def person(self, identifier):
        with self.db.connect() as conn:
            _, realm = self._access(conn)
            return self._one(conn, "hb_people", realm, identifier)

    @staticmethod
    def write_visit(conn, realm, actor, area, household, day, outcome, *, replace_outcome=False):
        area = text(area, "Village or service area", 100, True)
        household = text(household, "Household code", 60, True).upper()
        day = date_value(day, "Visit date")
        if outcome not in OUTCOMES:
            raise ValueError("Choose the visit outcome.")
        row = conn.execute("SELECT id FROM hb_visits WHERE realm=? AND area=? AND household=? AND day=?",
                           (realm, area, household, day)).fetchone()
        if row:
            if replace_outcome or outcome == OUTCOMES[0]:
                conn.execute("UPDATE hb_visits SET outcome=? WHERE realm=? AND id=?", (outcome, realm, row["id"]))
            return row["id"]
        return conn.execute("INSERT INTO hb_visits(realm,area,household,day,outcome,worker,created) VALUES(?,?,?,?,?,?,?)",
                            (realm, area, household, day, outcome, actor, now())).lastrowid

    def visit(self, area, household, day, outcome):
        with self.db.connect(write=True) as conn:
            actor, realm = self._access(conn, write=True)
            identifier = self.write_visit(conn, realm, actor.name, area, household, day, outcome, replace_outcome=True)
            self.event(conn, realm, actor.name, "Household visit logged", identifier, outcome)
            return identifier

    @staticmethod
    def age(person, day):
        if person["dob"]:
            return rules.elapsed_months(rules.iso_day(person["dob"], "Date of birth"), day)
        return person["age_months"] + rules.elapsed_months(rules.iso_day(person["age_as_of"], "Age reference date"), day)

    @staticmethod
    def prepare(person, values, draft=False):
        event = date_value(values.get("event_day"), "Screening date")
        raw = text(values.get("raw_value"), "Hb value", 20)
        measured_day = date_value(values["measured_day"], "Measurement date") if raw and values.get("measured_day") else None
        if raw and not draft and measured_day is None:
            raise ValueError("Record the measurement date.")
        if measured_day and measured_day > event:
            raise ValueError("Measurement date must be on or before the screening record date.")
        age = Store.age(person, measured_day or event)
        if age < 0:
            raise ValueError("Screening date is before the beneficiary's recorded birth.")
        unit, method = values.get("unit"), values.get("method")
        context = {"age": age, "sex": person["sex"], "context": values.get("context"),
                   "trimester": values.get("trimester"), "lactation_months": values.get("lactation_months"),
                   "altitude": values.get("altitude"), "smoking": values.get("smoking"),
                   "profile_id": values.get("profile", rules.DEFAULT_PROFILE),
                   "quality_confirmed": bool(values.get("quality_confirmed"))}
        result = rules.classify(value=None if draft else raw, unit=unit, method=method, **context)
        return event, measured_day, raw, context, result

    @staticmethod
    def write_screen(conn, realm, actor, person_id, values, *, draft=False, identifier=None, source="Field entry"):
        existing = Store._one(conn, "hb_screens", realm, identifier) if identifier else None
        request_key = text(values.get("request_key") or uuid4().hex, "Screening ID", 95, True)
        if existing is None:
            before = conn.execute("SELECT id,person_id FROM hb_screens WHERE realm=? AND request_key=?", (realm, request_key)).fetchone()
            if before:
                if before["person_id"] != person_id:
                    raise ValueError("This screening key belongs to another beneficiary.")
                return before["id"]
        if existing and (existing["status"] != "Draft" or existing["person_id"] != person_id):
            raise ValueError("A completed measurement is retained. Record a new repeat measurement instead.")
        person = Store._one(conn, "hb_people", realm, person_id)
        event, measured, raw, context, result = Store.prepare(person, values, draft)
        if not draft and not raw:
            raise ValueError("Save an incomplete screening as a draft.")
        if not draft:
            duplicate = conn.execute(
                """SELECT id FROM hb_screens WHERE realm=? AND person_id=? AND measured_day=?
                   AND measured_gl=? AND status='Completed'""",
                (realm, person_id, measured, float(result.measured_gl)),
            ).fetchone()
            if duplicate and not values.get("repeat"):
                raise ValueError("A matching measurement already exists. Mark an intentional repeat.")
        visit = None
        if values.get("household_visit"):
            visit = Store.write_visit(conn, realm, actor, person["area"], person["household"], event, OUTCOMES[0])
        fields = (
            visit, event, measured, person["area"], raw, values.get("unit") or "", values.get("method") or "",
            text(values.get("device"), "Device or lab reference", 120), actor, "Draft" if draft else "Completed",
            result.classification, float(result.measured_gl) if result.measured_gl else None,
            result.guideline_id, json.dumps(context), json.dumps(result.export()), text(values.get("notes"), "Test notes", 750),
            int(bool(values.get("repeat"))), int(bool(values.get("counselled"))), source, now(),
        )
        columns = ("visit_id,event_day,measured_day,area,raw_value,unit,method,device,worker,status,classification,"
                   "measured_gl,profile,context,result,notes,repeat,counselled,source,updated")
        if existing:
            setters = ",".join(f"{field}=?" for field in columns.split(","))
            conn.execute(f"UPDATE hb_screens SET {setters} WHERE realm=? AND id=?", (*fields, realm, identifier))
            return identifier
        placeholders = ",".join("?" for _ in fields)
        return conn.execute(f"INSERT INTO hb_screens(realm,person_id,request_key,{columns}) VALUES(?,?,?,{placeholders})",
                            (realm, person_id, request_key, *fields)).lastrowid

    def save_screen(self, person, values, draft=False, identifier=None):
        with self.db.connect(write=True) as conn:
            actor, realm = self._access(conn, write=True)
            saved = self.write_screen(conn, realm, actor.name, person, values, draft=draft, identifier=identifier)
            self.event(conn, realm, actor.name, "Draft saved" if draft else "Screening recorded", saved)
            return saved

    def set_counselled(self, identifier):
        with self.db.connect(write=True) as conn:
            actor, realm = self._access(conn, write=True)
            self._one(conn, "hb_screens", realm, identifier)
            conn.execute("UPDATE hb_screens SET counselled=1 WHERE realm=? AND id=?", (realm, identifier))
            self.event(conn, realm, actor.name, "Counselling recorded", identifier)

    @staticmethod
    def write_care(conn, realm, identifier, values, can_confirm):
        screen = Store._one(conn, "hb_screens", realm, identifier)
        if screen["status"] != "Completed":
            raise ValueError("Complete the screening before adding its care record.")
        referral, follow = values.get("referral_status"), values.get("follow_status")
        if referral not in REFERRALS or follow not in FOLLOW:
            raise ValueError("Choose a valid referral and follow-up status.")
        old = conn.execute("SELECT * FROM hb_care WHERE realm=? AND screen_id=?", (realm, identifier)).fetchone()
        decision = values.get("treatment_status", CARE[0]) if can_confirm else (old["treatment_status"] if old else CARE[0])
        if decision not in CARE:
            raise ValueError("Choose a valid documented treatment status.")
        decision_source = values.get("decision_source") if can_confirm else (old["decision_source"] if old else "")
        decision_date = values.get("decision_day") if can_confirm else (old["decision_day"] if old else None)
        referred = date_value(values["referred_day"], "Referral date") if values.get("referred_day") else None
        due = date_value(values["due_day"], "Follow-up date", future=True) if values.get("due_day") else None
        decided = date_value(decision_date, "Clinician decision date") if decision_date else None
        dest = text(values.get("destination"), "Referral destination", 140, referral != REFERRALS[0])
        if referral != REFERRALS[0] and referred is None:
            raise ValueError("Record the referral date.")
        if follow in ("Due", "Contacted") and due is None:
            raise ValueError("Choose a follow-up date.")
        if decision != CARE[0] and (not decision_source or not decided):
            raise ValueError("Record the clinician or facility reference and the documented decision date.")
        if any(day and day.isoformat() < screen["event_day"] for day in (referred, due, decided)):
            raise ValueError("Care dates must be on or after this screening date.")
        fields = (dest, referred, referral, due, follow, decision, decided, text(decision_source, "Clinician reference", 150),
                  text(values.get("notes"), "Follow-up notes", 1000), now())
        conn.execute("""INSERT INTO hb_care(realm,screen_id,destination,referred_day,referral_status,due_day,follow_status,
                        treatment_status,decision_day,decision_source,notes,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                        ON CONFLICT(realm,screen_id) DO UPDATE SET destination=excluded.destination,
                        referred_day=excluded.referred_day,referral_status=excluded.referral_status,due_day=excluded.due_day,
                        follow_status=excluded.follow_status,treatment_status=excluded.treatment_status,decision_day=excluded.decision_day,
                        decision_source=excluded.decision_source,notes=excluded.notes,updated=excluded.updated""", (realm, identifier, *fields))
        if can_confirm and decision != CARE[0]:
            conn.execute("""INSERT OR IGNORE INTO hb_treatment_log(realm,screen_id,decision_day,status,source)
                            VALUES(?,?,?,?,?)""", (realm, identifier, decided, decision, decision_source))
        return referral, follow, decision

    def save_care(self, identifier, values):
        with self.db.connect(write=True) as conn:
            actor, realm = self._access(conn, write=True)
            referral, follow, decision = self.write_care(conn, realm, identifier, values, actor.role == "admin")
            self.event(conn, realm, actor.name, "Care record updated", identifier, f"{referral} / {follow} / {decision}")

    @staticmethod
    def _where(realm, filters, person=None):
        clauses, args = ["s.realm=?"], [realm]
        for field, op, value in (("s.event_day", ">=", filters.start), ("s.event_day", "<=", filters.end),
                                 ("s.area", "=", filters.area), ("s.classification", "=", filters.classification),
                                 ("s.status", "=", filters.status), (AGE_SQL, "=", filters.age_group),
                                 ("s.person_id", "=", person), ("COALESCE(c.follow_status,'Not planned')", "=", filters.follow),
                                 ("COALESCE(c.referral_status,'Not referred')", "=", filters.referral)):
            if value is not None:
                clauses.append(f"{field}{op}?")
                args.append(value)
        if filters.start and filters.end and filters.start > filters.end:
            raise ValueError("Choose an end date on or after the start date.")
        if filters.query:
            clauses.append("instr(lower(p.name || ' ' || p.code || ' ' || p.household || ' ' || s.raw_value), lower(?))>0")
            args.append(filters.query)
        return " AND ".join(clauses), args

    def rows(self, filters=Filter(), person=None, *, limit=5000):
        with self.db.connect() as conn:
            _, realm = self._access(conn)
            where, params = self._where(realm, filters, person)
            return [dict(row) for row in conn.execute(
                f"SELECT {COLUMNS}, {AGE_SQL} AS age_group {JOINS} WHERE {where} ORDER BY s.event_day DESC,s.id DESC LIMIT ?",
                (*params, limit))]

    def aggregates(self, filters=Filter()):
        with self.db.connect() as conn:
            _, realm = self._access(conn)
            where, params = self._where(realm, filters)
            return [dict(row) for row in conn.execute(f"""SELECT s.event_day,s.area,s.status,s.classification,
                s.measured_gl,s.person_id,c.referral_status,c.follow_status,c.due_day,c.treatment_status,
                s.source,{AGE_SQL} AS age_group {JOINS} WHERE {where} ORDER BY s.event_day""", params)]

    def registered(self, area=None):
        with self.db.connect() as conn:
            _, realm = self._access(conn)
            return conn.execute("""SELECT COUNT(*) FROM hb_people WHERE realm=? AND (? IS NULL OR area=?)""",
                                (realm, area, area)).fetchone()[0]

    def screen(self, identifier):
        with self.db.connect() as conn:
            _, realm = self._access(conn)
            row = conn.execute(f"SELECT {COLUMNS} {JOINS} WHERE s.realm=? AND s.id=?", (realm, identifier)).fetchone()
            if row is None:
                raise PermissionError("That screening is unavailable in this workspace.")
            return dict(row)

    def dimensions(self):
        with self.db.connect() as conn:
            _, realm = self._access(conn)
            return [row[0] for row in conn.execute(
                "SELECT area FROM hb_people WHERE realm=? UNION SELECT area FROM hb_visits WHERE realm=? ORDER BY area",
                (realm, realm))]

    def latest(self):
        with self.db.connect() as conn:
            _, realm = self._access(conn)
            return conn.execute("SELECT MAX(event_day) FROM hb_screens WHERE realm=?", (realm,)).fetchone()[0]

    def daily(self, day, area=None):
        day = date_value(day, "Register date")
        with self.db.connect() as conn:
            _, realm = self._access(conn)
            homes = [dict(row) for row in conn.execute(
                """SELECT area,household,outcome,worker FROM hb_visits WHERE realm=? AND day=?
                   AND (? IS NULL OR area=?) ORDER BY area,household""", (realm, day, area, area))]
            decisions = conn.execute(
                """SELECT COUNT(DISTINCT s.person_id) FROM hb_treatment_log c
                   JOIN hb_screens s ON c.realm=s.realm AND c.screen_id=s.id WHERE c.realm=? AND c.decision_day=?
                   AND (? IS NULL OR s.area=?)""", (realm, day, area, area)).fetchone()[0]
            referrals = conn.execute(
                """SELECT COUNT(DISTINCT s.person_id) FROM hb_care c JOIN hb_screens s ON c.realm=s.realm AND c.screen_id=s.id
                   WHERE c.realm=? AND c.referred_day=? AND c.referral_status!='Not referred'
                   AND (? IS NULL OR s.area=?)""", (realm, day, area, area)).fetchone()[0]
            criteria, values = self._where(realm, Filter(start=day.isoformat(), end=day.isoformat(), area=area))
            rows = conn.execute(f"SELECT {COLUMNS} {JOINS} WHERE {criteria} ORDER BY s.measured_day DESC,s.id DESC", values).fetchall()
        latest, completed = {}, set()
        for item in rows:
            if item["status"] == "Completed":
                if item["person_id"] not in completed:
                    latest[item["person_id"]] = item["classification"]
                completed.add(item["person_id"])
            else:
                latest.setdefault(item["person_id"], "Pending")
        return {
            "Households visited": len(homes), "People screened": len(completed),
            "No anaemia on this test": sum(value == rules.CLASSES[0] for value in latest.values()),
            "Low Hb / needs assessment": sum(value in rules.LOW for value in latest.values()),
            "Result needs review": sum(value == "Needs review" for value in latest.values()),
            "Draft only": sum(value == "Pending" for value in latest.values()),
            "Clinician-documented treatment decisions": decisions,
            "People referred": referrals,
        }, homes

    def log_export(self, kind, identifier=None):
        with self.db.connect(write=True) as conn:
            actor, realm = self._access(conn)
            if identifier is not None:
                self._one(conn, "hb_screens", realm, identifier)
            if not self.demo:
                self.event(conn, realm, actor.name, "Report prepared", identifier, kind)

    def events(self, identifier=None):
        with self.db.connect() as conn:
            _, realm = self._access(conn)
            if identifier is not None:
                self._one(conn, "hb_screens", realm, identifier)
                clause = " AND object_id=? AND action IN ('Draft saved','Screening recorded','Counselling recorded','Care record updated')"
                params = (realm, identifier)
            else:
                clause, params = "", (realm,)
            return [dict(row) for row in conn.execute(f"SELECT * FROM hb_events WHERE realm=?{clause} ORDER BY id DESC LIMIT 150", params)]

    def imports(self):
        with self.db.connect() as conn:
            _, realm = self._access(conn)
            return [dict(row) for row in conn.execute("SELECT * FROM hb_imports WHERE realm=? ORDER BY id DESC LIMIT 40", (realm,))]
