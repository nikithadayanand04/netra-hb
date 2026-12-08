"""Household visits, beneficiary profiles, guided tests and the care queue."""

from datetime import date
import json
from uuid import uuid4

import pandas as pd
import plotly.express as px
import streamlit as st

from netra.anaemia import explain, rules
from netra.anaemia.store import CARE, FOLLOW, OUTCOMES, REFERRALS, Filter

from .shared import assistant, go, mode_for, patient_box, report_download, table


def _choice(options, selected):
    return options.index(selected) if selected in options else 0


def _date(value):
    return rules.iso_day(value, "Date") if value else None


def _pick_person(view, people, key):
    options = {row["id"]: row for row in people}
    preferred = st.session_state.pop("hb_preferred_person", None)
    if preferred and preferred not in options:
        options[preferred] = view.store.person(preferred)
    if not options:
        st.info("Add a beneficiary or change your search.")
        return None
    if preferred in options:
        st.session_state.pop(key, None)
    focus = st.selectbox("Choose beneficiary", list(options), index=_choice(list(options), preferred),
                         format_func=lambda identifier: f'{options[identifier]["name"]} · {options[identifier]["code"]}',
                         key=key)
    return options[focus]


def visits(view):
    when = _date(view.store.latest()) if view.demo else rules.today()
    if view.write:
        with st.form("hb-visit-entry", clear_on_submit=True):
            st.subheader("Log a house visit")
            a, b = st.columns(2)
            area = a.text_input("Village or service area", max_chars=100)
            house = b.text_input("Household code", max_chars=60)
            day = st.date_input("Visit date", value=when, max_value=rules.today())
            outcome = st.radio("What happened?", OUTCOMES)
            if st.form_submit_button("Save house visit", type="primary"):
                view.store.visit(area, house, day, outcome)
                st.success("House visit saved. Open Daily tally to check the count.")
    else:
        st.button("Log a house in My records", on_click=mode_for, args=("visits",))
    day = st.date_input("See household visits for", value=when or rules.today(), max_value=rules.today())
    _, homes = view.store.daily(day)
    if not len(table(homes, ("area", "household", "outcome"))):
        st.info("No household visits for this date.")


def people(view):
    query = st.text_input("Search by name, beneficiary ID or household", max_chars=100, key="hb_people_query")
    area = st.selectbox("Service area", (None, *view.store.dimensions()), format_func=lambda value: value or "All areas",
                        key="hb_people_area")
    if view.write:
        with st.expander("Add a beneficiary", expanded=not view.store.registered()):
            _person_form(view)
    elif view.demo:
        st.button("Add a beneficiary in My records", on_click=mode_for, args=("people",))
    roster = view.store.people(query, area)
    person = _pick_person(view, roster, "hb_profile_person")
    if not person:
        return
    st.subheader(person["name"])
    age = view.store.age(person, rules.today())
    st.caption(f'{person["code"]} · {person["area"]} · {person["household"]} · {age // 12} years {age % 12} months')
    a, b = st.columns(2)
    a.button("Open screening history", on_click=go, args=("results", person["id"]), width="stretch")
    if view.write:
        b.button("Record a test for this person", on_click=go, args=("screen", person["id"]), type="primary", width="stretch")
        with st.expander("Correct beneficiary details"):
            _person_form(view, person)
    history = view.store.rows(person=person["id"], limit=6)
    if len(history):
        table(history, ("event_day", "status", "classification", "raw_value", "unit", "follow_status"))


def _person_form(view, person=None):
    identifier = person["id"] if person else None
    old = person or {}
    with st.form(f"hb-person-edit-{identifier}"):
        name = st.text_input("Name or appropriate identifier", old.get("name", ""), max_chars=100)
        a, b = st.columns(2)
        area = a.text_input("Village or service area", old.get("area", ""), max_chars=100)
        house = b.text_input("Household code", old.get("household", ""), max_chars=60)
        code = st.text_input("Beneficiary ID (optional)", old.get("code", ""), max_chars=40,
                             help="Leave blank to get an ID automatically.")
        sex = st.selectbox("Recorded sex for the Hb guideline", rules.SEXES,
                           index=_choice(rules.SEXES, old.get("sex", "Unknown")))
        a, b = st.columns(2)
        dob = a.date_input("Date of birth, if known", value=_date(old.get("dob")), min_value=date(1900, 1, 1), max_value=rules.today())
        age = b.number_input("Estimated age in months if date of birth is unknown", min_value=0, max_value=1440,
                             value=old.get("age_months"), step=1)
        years = st.number_input("Or estimated age in whole years", min_value=0, max_value=120, value=None, step=1)
        age_day = st.date_input("Date the estimated age was recorded", value=_date(old.get("age_as_of")) or rules.today(),
                                max_value=rules.today())
        consent = st.checkbox("I recorded the beneficiary’s permission or programme acknowledgement.",
                              value=bool(old.get("acknowledgement")))
        if st.form_submit_button("Save beneficiary", type="primary"):
            if not dob and years is not None and age is not None:
                raise ValueError("Use one estimated age field, in months or in years.")
            if age is None and years is not None:
                age = years * 12
            saved = view.store.save_person(dict(name=name, code=code, area=area, household=house, sex=sex, dob=dob,
                                                age_months=age, age_as_of=age_day, acknowledgement=consent), identifier)
            go("people", person=saved)
            st.toast("Beneficiary saved.")
            st.rerun()


def screen(view):
    if not view.write:
        st.info("Use My records to enter a screening. The practice examples can be opened in Results & history.")
        st.button("Open a screening example", on_click=go, args=("results",))
        if view.demo:
            st.button("Practice entering a screening in My records", on_click=mode_for, args=("screen",), type="primary")
        return
    roster = view.store.people()
    if not roster:
        st.info("Register a beneficiary before starting the test.")
        st.button("Register a beneficiary", on_click=go, args=("people",), type="primary")
        return
    person = _pick_person(view, roster, "hb_screen_person")
    if person is None:
        return
    a, b = st.columns([2, 1])
    a.caption(f'{person["code"]} · {person["area"]} · {person["household"]} · {person["sex"]}')
    b.button("Correct beneficiary details", on_click=go, args=("people", person["id"]), key="hb-correct-person")
    previous = view.store.rows(person=person["id"], limit=15)
    with st.expander("Previous tests for this beneficiary"):
        if not len(table(previous, ("event_day", "status", "classification", "raw_value", "unit"))):
            st.caption("This is the first recorded screening.")
    drafts = {row["id"]: row for row in previous if row["status"] == "Draft"}
    draft_id = st.selectbox("Screening record", [None, *drafts],
                            format_func=lambda value: f'Resume draft · {drafts[value]["event_day"]}' if value else "New screening")
    existing = drafts.get(draft_id) or {}
    context = json.loads(existing.get("context", "{}"))
    form_key = f'{person["id"]}-{draft_id}'
    pending = st.session_state.get("hb_candidate")
    if pending and pending["key"] != form_key:
        del st.session_state["hb_candidate"]
        pending = None
    with st.form("hb-screen-form-" + form_key):
        st.subheader("1. Confirm who is being tested")
        age = view.store.age(person, rules.today())
        st.write(f'{person["name"]} · {age // 12} years {age % 12} months today')
        st.caption("The guideline uses the beneficiary’s age on the measurement date.")
        st.subheader("2. Record the blood Hb test")
        a, b = st.columns(2)
        event_day = a.date_input("Screening record date", value=_date(existing.get("event_day")) or rules.today(), max_value=rules.today())
        measured_day = b.date_input("Measurement date", value=_date(existing.get("measured_day")) or event_day, max_value=rules.today())
        raw = a.text_input("Measured Hb (as displayed)", existing.get("raw_value", ""), max_chars=20)
        unit = b.selectbox("Unit printed with the number", rules.UNITS, index=_choice(rules.UNITS, existing.get("unit")))
        method = a.selectbox("Blood test method", rules.METHODS, index=_choice(rules.METHODS, existing.get("method", rules.METHODS[-1])))
        device = b.text_input("Device or laboratory reference (optional)", existing.get("device", ""), max_chars=120)
        st.subheader("3. Confirm the guideline details")
        a, b = st.columns(2)
        default_context = "Not applicable" if person["sex"] == "Male" and age >= 144 else "Unknown"
        state = a.selectbox("Pregnancy or lactation status", rules.CONTEXTS,
                            index=_choice(rules.CONTEXTS, context.get("context", default_context)))
        trimester = b.selectbox("Pregnancy trimester, if applicable", (None, 1, 2, 3),
                                index=_choice((None, 1, 2, 3), context.get("trimester")))
        lactation = a.number_input("Months since birth, if breastfeeding 0–6 months", 0, 6, value=context.get("lactation_months"))
        altitude = b.number_input("Residence elevation in metres", 0, 4999, value=context.get("altitude"), step=1,
                                  help="Use the figure approved for the beneficiary’s village. If unknown, leave blank for review.")
        smoking_options = ("Unknown", *rules.config()["smoking_gl"])
        smoking = a.selectbox("Cigarette smoking status", smoking_options, index=_choice(smoking_options, context.get("smoking", "Unknown")))
        profiles = rules.config()["profiles"]
        profile = b.selectbox("Guideline", list(profiles), format_func=lambda key: profiles[key]["label"],
                              index=_choice(list(profiles), existing.get("profile", st.session_state.get("hb_profile", rules.DEFAULT_PROFILE))))
        quality = st.checkbox("I checked the blood result, unit and test quality.", value=context.get("quality_confirmed", False))
        house = st.checkbox("Count this as a household visit", value=(bool(existing.get("visit_id")) if existing else True))
        repeat = st.checkbox("This is an intentional repeat measurement", value=bool(existing.get("repeat")))
        notes = st.text_area("Test notes (optional)", existing.get("notes", ""), max_chars=750)
        col1, col2 = st.columns(2)
        save_draft = col1.form_submit_button("Save draft")
        review = col2.form_submit_button("Review Hb result", type="primary")
        if save_draft or review:
            candidate = dict(event_day=event_day, measured_day=measured_day, raw_value=raw, unit=unit, method=method,
                             device=device, context=state, trimester=trimester, lactation_months=lactation, altitude=altitude,
                             smoking=smoking, profile=profile, quality_confirmed=quality, household_visit=house,
                             repeat=repeat, notes=notes, request_key=uuid4().hex)
            if save_draft:
                saved = view.store.save_screen(person["id"], candidate, draft=True, identifier=draft_id)
                st.session_state.pop("hb_candidate", None)
                go("results", person=person["id"], screen=saved)
                st.rerun()
            record = view.store.prepare(person, candidate)[-1].export()
            pending = {"key": form_key, "candidate": candidate, "result": record}
            st.session_state["hb_candidate"] = pending
    if pending:
        st.subheader("4. Check and save")
        result = pending["result"]
        candidate = pending["candidate"]
        patient_box(result, view, candidate["raw_value"], candidate["unit"])
        st.caption(f'{candidate["method"]} · tested {candidate["measured_day"]} · {result["guideline"]}')
        st.caption("Changed an entry above? Select Review Hb result again before saving.")
        if st.button("Confirm and save result", type="primary", disabled=result["classification"] == "Pending"):
            saved = view.store.save_screen(person["id"], candidate, identifier=draft_id)
            del st.session_state["hb_candidate"]
            go("results", person=person["id"], screen=saved)
            st.rerun()


def results(view):
    query = st.text_input("Find by name, beneficiary ID, household code or Hb value", max_chars=100, key="hb-results-search")
    if query:
        matching = view.store.rows(Filter(query=query), limit=100)
        ids = {row["person_id"] for row in matching}
        direct = {row["id"]: row for row in view.store.people(query)}
        # An Hb search may find older profiles outside the display page.
        for row in matching:
            direct.setdefault(row["person_id"], {"id": row["person_id"], "name": row["name"], "code": row["code"]})
        roster = list(direct.values())
        if not ids and not roster:
            st.caption("No matching test or beneficiary.")
    else:
        roster = view.store.people()
        recent = view.store.rows(limit=1)
        if recent and "hb_preferred_person" not in st.session_state and "hb_history_person" not in st.session_state:
            st.session_state["hb_preferred_person"] = recent[0]["person_id"]
    person = _pick_person(view, roster, "hb_history_person")
    if not person:
        return
    tests = view.store.rows(person=person["id"], limit=300)
    a, b = st.columns(2)
    result_filter = a.selectbox("Result category", (None, *rules.CLASSES), format_func=lambda value: value or "All results")
    date_filter = b.date_input("Screening date to find", value=None, max_value=rules.today())
    candidates = {row["id"]: row for row in tests if (not result_filter or row["classification"] == result_filter)
                  and (not date_filter or row["event_day"] == date_filter.isoformat())}
    if not candidates:
        st.info("There is no screening for this beneficiary and selection.")
        return
    preferred = st.session_state.pop("hb_preferred_screen", None)
    identifier = st.selectbox("Open a test", list(candidates), index=_choice(list(candidates), preferred),
                              format_func=lambda key: f'{candidates[key]["event_day"]} · {candidates[key]["classification"]} · #{key}',
                              key=f'hb-history-screen-{person["id"]}')
    row = view.store.screen(identifier)
    result = json.loads(row["result"])
    st.subheader(view.t(("Show this to the beneficiary", "ಫಲಾನುಭವಿಗೆ ಇದನ್ನು ತೋರಿಸಿ", "लाभार्थी को यह दिखाएँ")))
    patient_box(result, view, row["raw_value"] if row["status"] == "Completed" else "", row["unit"], speak=True)
    st.caption(f'{row["event_day"]} · {row["method"]} · {result["guideline"]}')
    if result["classification"] == "Severe anaemia":
        st.error(view.t(explain.SCRIPT["urgent"]))
    if row["destination"]:
        st.write(f'Referral destination: {row["destination"]} · {row["referral_status"]}')
    if row["due_day"]:
        st.write(f'Next recorded contact: {row["due_day"]}')
    a, b = st.columns(2)
    if row["status"] == "Completed" and view.write:
        if a.button("Mark counselling given", disabled=bool(row["counselled"]), key=f"hb-counsel-{identifier}"):
            view.store.set_counselled(identifier)
            st.rerun()
        b.button("Open care record", on_click=go, args=("care", None, identifier), key=f"hb-care-{identifier}")
    elif row["status"] == "Draft" and view.write:
        a.button("Open screening drafts", on_click=go, args=("screen", person["id"]), key=f"hb-resume-{identifier}")
    with st.expander("What can I say to the patient?"):
        assistant(view, result, f"record-{identifier}")
    with st.expander("Measurement and guideline details"):
        st.write(f'Measured {result["measured_gl"] or "pending"} g/L · adjusted {result["adjusted_gl"] or "review"} g/L')
        st.write(result["group"] or result["reason"])
        st.caption(result["reference"] + " · rules revision " + result["revision"])
        st.write(row["notes"] or "No test notes recorded.")
    st.subheader("Previous Hb measurements")
    timeline = pd.DataFrame(tests)
    measured = timeline[timeline["measured_gl"].notna() & (timeline["status"] == "Completed")].copy()
    if len(measured):
        measured["Hb (g/dL)"] = measured["measured_gl"] / 10
        st.plotly_chart(px.scatter(measured, x="measured_day", y="Hb (g/dL)", color="classification",
                                  hover_data=["method", "id"]), key=f"hb-history-{person['id']}")
    table(timeline, ("event_day", "measured_day", "raw_value", "unit", "method", "classification", "referral_status", "follow_status"))
    if row["status"] == "Completed":
        report_download(view, f"hb-screening-{identifier}",
                        "Synthetic classroom screening" if view.demo else "NETRA Hb screening result", [
            ("Beneficiary ID", row["code"]), ("Screening date", row["event_day"]), ("Measured date", row["measured_day"]),
            ("Reported Hb", f'{row["raw_value"]} {row["unit"]}'), ("Method", row["method"]),
            ("Classification", result["classification"]), ("Guideline", result["guideline"]), ("Source", result["source"]),
            ("What to say", explain.result_script(result, "en")), ("Referral destination", row["destination"] or "Not recorded"),
            ("Follow-up date", row["due_day"] or "Not recorded"), ("Generated in India", rules.today()),
        ], identifier=identifier)


def care(view):
    choices = ("Needs assessment", "Overdue", "Scheduled", "Previously contacted / completed", "Treatment decisions", "All completed tests")
    choice = st.selectbox("Care list", choices, key="hb_care_kind")
    query = st.text_input("Find by name, ID or household", max_chars=100, key="hb_care_query")
    rows = view.store.rows(Filter(status="Completed", query=query))
    sample_day = view.store.latest() if view.demo else rules.today().isoformat()
    picked = st.session_state.pop("hb_preferred_screen", None)
    predicates = {
        choices[0]: lambda row: row["classification"] in rules.LOW | {"Needs review"},
        choices[1]: lambda row: row["due_day"] and row["due_day"] < sample_day and row["follow_status"] in ("Due", "Contacted"),
        choices[2]: lambda row: row["follow_status"] in ("Due", "Contacted"),
        choices[3]: lambda row: row["follow_status"] in ("Contacted", "Completed"),
        choices[4]: lambda row: row["treatment_status"] in CARE[1:],
        choices[5]: lambda row: True,
    }
    entries = {row["id"]: row for row in rows if predicates[choice](row) or row["id"] == picked}
    st.caption("A low Hb result flags the need for assessment. The treatment list reflects separately documented clinician decisions.")
    if not entries:
        st.info("No saved records in this care list. Change the filter or record a screening.")
        return
    table(list(entries.values())[:100], ("code", "name", "event_day", "classification", "destination", "due_day", "follow_status", "treatment_status"))
    if picked in entries:
        st.session_state.pop("hb_care_open", None)
    identifier = st.selectbox("Open a care record", list(entries), index=_choice(list(entries), picked),
                              format_func=lambda key: f'{entries[key]["name"]} · #{key} · {entries[key]["classification"]}',
                              key="hb_care_open")
    row = view.store.screen(identifier)
    result = json.loads(row["result"])
    patient_box(result, view, row["raw_value"], row["unit"])
    if result["classification"] == "Severe anaemia":
        st.error("Contact the ANM or local health team now for urgent referral. Arrange care before finishing this form.")
    if view.write:
        _care_form(view, row)
    else:
        st.write(f'{row["destination"] or "No referral destination recorded"} · {row["follow_status"] or "No follow-up recorded"}')
        st.caption(row["care_notes"] or "No notes recorded.")
    with st.expander("Recorded changes and contacts"):
        events = view.store.events(identifier)
        if not len(table(events, ("created", "actor", "action", "details"))):
            st.caption("No separate changes have been recorded.")


def _care_form(view, row):
    identifier = row["id"]
    with st.form(f"hb-care-record-{identifier}"):
        a, b = st.columns(2)
        referral = a.selectbox("Referral status", REFERRALS, index=_choice(REFERRALS, row["referral_status"]))
        destination = b.text_input("Referral destination (PHC, FRU or hospital)", row["destination"] or "", max_chars=140)
        referred = a.date_input("Date referred", value=_date(row["referred_day"]), max_value=rules.today())
        follow = b.selectbox("Follow-up status", FOLLOW, index=_choice(FOLLOW, row["follow_status"]))
        due = a.date_input("Next follow-up / retest date", value=_date(row["due_day"]), min_value=date(1900, 1, 1))
        notes = st.text_area("Latest contact or referral outcome notes", row["care_notes"] or "", max_chars=1000)
        decision, decision_day, source = CARE[0], None, ""
        if view.actor.role == "admin":
            st.write("**Record a clinician’s documented decision**")
            decision = st.selectbox("Treatment status from the clinician’s record", CARE,
                                    index=_choice(CARE, row["treatment_status"]))
            source = st.text_input("Clinician or facility record reference", row["decision_source"] or "", max_chars=150)
            decision_day = st.date_input("Date on the clinician’s decision", value=_date(row["decision_day"]), max_value=rules.today())
        elif row["treatment_status"]:
            st.caption(row["treatment_status"])
        if st.form_submit_button("Save referral and follow-up", type="primary"):
            view.store.save_care(identifier, dict(referral_status=referral, destination=destination, referred_day=referred,
                                                  follow_status=follow, due_day=due, notes=notes, treatment_status=decision,
                                                  decision_day=decision_day, decision_source=source))
            st.toast("Care record saved.")
            go("care", screen=identifier)
            st.rerun()
