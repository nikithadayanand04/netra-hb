"""Anonymous summaries, the daily register, counselling and quality checks."""

from collections import Counter
from datetime import date, timedelta
from dataclasses import replace
import json

import pandas as pd
import plotly.express as px
import streamlit as st

from netra.anaemia import explain, intake, rules
from netra.anaemia.store import AGES, CARE, Filter

from . import insights
from .shared import assistant, button, mode_for, report_download, table

PALETTE = ["#187767", "#3274a3", "#dea252", "#b84d57", "#8b7daa", "#718399"]


def _day(view):
    return rules.iso_day(view.store.latest(), "Demo date") if view.demo else rules.today()


def _tally_cards(values):
    summaries = ("Households visited", "People screened", "No anaemia on this test", "Low Hb / needs assessment")
    with st.container(key="hb_daily_grid"):
        for col, k in zip(st.columns(4), summaries):
            col.metric(k, values[k], border=True)


def today(view):
    as_of = _day(view)
    st.caption(f"{'Synthetic classroom activity' if view.demo else 'Today in India'} · {as_of.strftime('%d %B %Y')}")
    tally, _ = view.store.daily(as_of)
    _tally_cards(tally)
    for col, page in zip(st.columns(3), ("visits", "screen", "care")):
        with col:
            button(view, page, key="today-" + page, type="primary" if page == "screen" else "secondary", width="stretch")
    all_rows = view.store.aggregates()
    complete = [row for row in all_rows if row["status"] == "Completed"]
    with st.container(key="hb_summary_grid"):
        for col, (title, count) in zip(st.columns(4), (
            ("Registered beneficiaries", view.store.registered()),
            ("Completed screens", len(complete)),
            ("Draft screens", sum(row["status"] == "Draft" for row in all_rows)),
            ("People with overdue follow-up", len({row["person_id"] for row in all_rows if
              row["due_day"] and row["due_day"] < as_of.isoformat() and row["follow_status"] in ("Due", "Contacted")})),
        )):
            col.metric(title, count, border=True)
    if all_rows:
        _trends(pd.DataFrame(all_rows), "Monthly", "dashboard")
        insights.show_care_funnel(pd.DataFrame(all_rows), key="today")
        st.caption(f'Latest screening date: {view.store.latest()} · scope: {"8 synthetic rural collections" if view.demo else "your signed-in account"}')
        activity = view.store.rows(limit=8)
        st.subheader("Recent screening activity")
        table(activity, ("event_day", "classification", "area", "status", "referral_status", "follow_status"))
        if view.demo:
            st.caption("Demo households and measurements are fictional examples. The dashboard describes the sample only.")
    else:
        st.info("Start by registering a beneficiary or recording a house visit.")


def daily(view):
    a, b = st.columns(2)
    day = a.date_input("Day to count", value=_day(view), max_value=rules.today(), key="hb_tally_day")
    area = b.selectbox("Village or area", (None, *view.store.dimensions()),
                       format_func=lambda value: value or "All areas", key="hb_tally_area")
    counts, homes = view.store.daily(day, area)
    _tally_cards(counts)
    a, b = st.columns(2)
    a.metric("People referred", counts["People referred"], border=True)
    b.metric("Clinician-documented treatment decisions", counts["Clinician-documented treatment decisions"], border=True)
    st.caption(f'{counts["Result needs review"]} results need review · {counts["Draft only"]} people have a draft only. '
               "Each person is counted once per day using their latest completed result. Referral and treatment counts use their respective record dates.")
    st.subheader("Households visited")
    if not len(table(homes, ("area", "household", "outcome"))):
        st.info("There are no house visits for the selected date.")
    report_download(view, "hb-daily-tally", "Synthetic daily tally" if view.demo else "NETRA daily tally",
                    [("Register date", day), ("Service area", area or "All areas"), *counts.items(),
                     ("Generated in India", rules.today())])


def _trends(frame, interval, key):
    if not len(frame):
        return
    freq = {"Daily": "D", "Weekly": "W-SUN", "Monthly": "M", "Yearly": "Y"}[interval]
    view = frame.assign(period=pd.to_datetime(frame.event_day).dt.to_period(freq).astype(str))
    series = view.groupby(["period", "status"]).size().rename("Screenings").reset_index()
    st.plotly_chart(px.bar(series, x="period", y="Screenings", color="status",
                          labels={"period": "Period", "status": "Screening status"},
                          color_discrete_sequence=PALETTE), key="hb-trend-" + key, width="stretch")


def _reset_analytics():
    for key in ("hb_a_start", "hb_a_end", "hb_a_area", "hb_a_status", "hb_a_age", "hb_a_category"):
        st.session_state.pop(key, None)


def analytics(view):
    as_of = _day(view)
    lo = as_of.replace(month=1, day=1) if view.demo else as_of - timedelta(days=30)
    a, b, c = st.columns(3)
    start = a.date_input("From", value=lo, max_value=rules.today(), key="hb_a_start")
    end = b.date_input("Through", value=as_of, max_value=rules.today(), key="hb_a_end")
    area = c.selectbox("Service area", (None, *view.store.dimensions()), format_func=lambda v: v or "All areas", key="hb_a_area")
    a, b, c = st.columns(3)
    status = a.selectbox("Screening status", (None, "Completed", "Draft"), format_func=lambda v: v or "All", key="hb_a_status")
    age = b.selectbox("Age group", (None, *AGES), format_func=lambda v: v or "All", key="hb_a_age")
    category = c.selectbox("Hb category", (None, *rules.CLASSES), format_func=lambda v: explain.label(v, view.lang) if v else "All", key="hb_a_category")
    st.button("Reset filters", on_click=_reset_analytics)
    filters = Filter(start.isoformat(), end.isoformat(), area, category, status, age)
    current = view.store.aggregates(filters)
    if not current:
        st.info("No screenings match these filters.")
        return
    frame = pd.DataFrame(current)
    done = frame[frame.status == "Completed"]
    totals = {
        "Screening records": len(frame), "Completed tests": len(done), "Pending drafts": int((frame.status == "Draft").sum()),
        "Unique people tested": int(done.person_id.nunique()),
    }
    with st.container(key="hb_summary_grid"):
        for col, (name, count) in zip(st.columns(4), totals.items()):
            col.metric(name, count, border=True)
    period_days = (end - start).days + 1
    if start.toordinal() > period_days:
        previous = replace(filters, start=(start - timedelta(days=period_days)).isoformat(), end=(start - timedelta(days=1)).isoformat())
        old = view.store.aggregates(previous)
        st.caption(f'{len(old)} screening records in the preceding {period_days} days using the same filters.')
    st.caption("Population coverage is shown only for a verified eligible population. No denominator is recorded in this workspace.")
    interval = st.selectbox("Group dates by", ("Daily", "Weekly", "Monthly", "Yearly"), index=2)
    _trends(frame, interval, "analysis")
    left, right = st.columns(2)
    with left:
        distribution = frame.groupby("classification").size().rename("Count").reset_index()
        fig = px.bar(distribution, x="classification", y="Count", color_discrete_sequence=PALETTE,
                     custom_data=["classification"], labels={"classification": "Screening result"})
        fig.update_layout(clickmode="event+select")
        selected = st.plotly_chart(fig, key="hb-class-fig", on_select="rerun", selection_mode="points")
    with right:
        measured = done.dropna(subset=["measured_gl"]).copy()
        if len(measured):
            measured["Hb (g/dL)"] = measured["measured_gl"] / 10
            st.plotly_chart(px.histogram(measured, x="Hb (g/dL)", color_discrete_sequence=["#3274a3"]), key="hb-hist")
        else:
            st.caption("Measured Hb values will appear after you record a blood result.")
    if selected.selection.points:
        label = selected.selection.points[0]["customdata"][0]
        st.caption(f"Details for {label}")
        proof = frame[frame.classification == label].groupby(["area", "age_group"]).size().rename("Screening records").reset_index()
        table(proof)
    st.subheader("Screening by service area")
    geo = frame.groupby(["area", "classification"]).size().rename("Screening records").reset_index()
    st.plotly_chart(px.bar(geo, x="area", y="Screening records", color="classification", color_discrete_sequence=PALETTE),
                    key="hb-area-fig")
    st.caption("Only aggregate counts are shown. Screening results from people tested do not establish community prevalence.")
    st.subheader("Care and follow-up in this selection")
    counts = Counter()
    for row in current:
        counts[f'Referral · {row["referral_status"] or "Not recorded"}'] += 1
        counts[f'Follow-up · {row["follow_status"] or "Not planned"}'] += 1
        if row["treatment_status"] in CARE[1:]:
            counts["Clinician-documented treatment record"] += 1
        if row["classification"] == "Needs review":
            counts["Data quality · result needs review"] += 1
    table([{"Measure": label, "Screening records": count} for label, count in counts.items()])
    insights.show_village_heatmap(frame)
    insights.show_care_funnel(frame)
    insights.show_before_after(frame)
    rows = [(row["classification"], row["Count"]) for _, row in distribution.iterrows()]
    report_download(view, "hb-screening-analytics", "Synthetic screening analytics" if view.demo else "NETRA screening analytics",
                    [("Period", f"{start} through {end}"), ("Service area", area or "All areas"),
                     ("Age group", age or "All"), ("Coverage", "Eligible population denominator is unavailable."),
                     *totals.items(), *rows, *counts.items(), ("Generated in India", rules.today())], geo)


def talk(view):
    for topic, heading, source in (
        ("cause", ("What is Hb?", "Hb ಎಂದರೇನು?", "Hb क्या है?"), rules.WHO_EDUCATION),
        ("food", ("Food and iron", "ಆಹಾರ ಮತ್ತು ಕಬ್ಬಿಣ", "खानपान और आयरन"), rules.WHO_EDUCATION),
        ("follow", ("Going back for care", "ಮರುಭೇಟಿ", "अगली मुलाकात"), rules.AMB_PROGRAM),
        ("urgent", ("When to get help now", "ತುರ್ತು ಸಹಾಯ", "अभी मदद कब लें"), rules.AMB + "#page=56"),
    ):
        with st.container(border=True):
            st.subheader(view.t(heading))
            st.write(view.t(explain.SCRIPT[topic]))
            st.markdown(f"[Source]({source})")
    st.subheader("Ask the explanation assistant")
    st.caption("The offline assistant matches questions to approved explanations. Use Results & history for the words to say about a specific test.")
    assistant(view)


def settings(view):
    profiles = rules.config()["profiles"]
    st.subheader("Guideline for new screenings")
    selected = st.selectbox("Default guideline", list(profiles), format_func=lambda key: profiles[key]["label"],
                            key="hb_profile")
    st.markdown(f'[View the guideline]({profiles[selected]["source"]})')
    st.caption(profiles[selected]["reference"] + " · Rule revision " + rules.RULE_REVISION)
    st.subheader("Data quality")
    rows = view.store.rows(Filter(classification="Needs review"), limit=25)
    if rows:
        review = [{**row, "Reason": json.loads(row["result"])["reason"]} for row in rows]
        table(review, ("code", "event_day", "method", "Reason"))
        st.caption("Open the beneficiary history to record a verified repeat. Earlier measurements remain available.")
    else:
        st.caption("No saved screening results require verification.")
    st.subheader("Dataset library and imports")
    jobs = view.store.imports()
    if jobs:
        table(jobs, ("filename", "accepted", "skipped", "created"))
    else:
        st.caption("No imported datasets in this workspace yet.")
    if view.demo:
        aliases = list(sorted(intake.ASSETS.glob("*.csv")))
        chosen = st.selectbox("Original synthetic dataset", aliases, format_func=lambda path: path.name)
        st.download_button("Download example CSV", chosen.read_bytes(), chosen.name, "text/csv")
        st.button("Import your own data in My records", on_click=mode_for, args=("data",))
    elif view.write:
        _import(view)
    with st.expander("Recent activity and changes"):
        if not len(table(view.store.events(), ("created", "actor", "action", "details"))):
            st.caption("New activity will appear here.")
    if view.actor.role == "admin":
        with st.expander("Manage local worker accounts"):
            st.caption("Add an ASHA account as an Analyst so the worker can record visits and screens. Each account has its own private register.")
            table(view.db.accounts(view.store.token), ("username", "role", "active"))
            with st.form("hb-add-worker", clear_on_submit=True):
                name = st.text_input("New worker username", max_chars=48)
                password = st.text_input("Worker password", type="password", max_chars=256)
                role = st.selectbox("Worker role", ("analyst", "viewer", "admin"))
                if st.form_submit_button("Create worker account"):
                    view.db.add_account(view.store.token, name, password, role)
                    st.toast("Worker account created.")
                    st.rerun()
    st.caption("Local storage · forms and drafts work while the local server is running without internet.")
    if st.button("Sign out"):
        view.db.logout(view.store.token)
        for key in list(st.session_state):
            if key.startswith("hb_"):
                del st.session_state[key]
        st.rerun()


def _import(view):
    st.caption("Use a UTF-8 screening CSV. Download the header template or use a demo dataset to check the required formats.")
    template = ",".join(intake.FIELDS) + "\n"
    st.download_button("Download CSV template", template, "netra-hb-template.csv", "text/csv")
    upload = st.file_uploader("Upload screening CSV", type=["csv"], max_upload_size=4)
    if upload is None:
        return
    content = upload.getvalue()
    rows, issues = intake.parse(content)
    st.write(f"{len(rows)} rows pass formatting checks. {len(issues)} rows need correction.")
    if issues:
        st.dataframe(issues, hide_index=True)
    counts = Counter(row[2] for row in rows)
    table([{"Proposed result": label, "Rows": count} for label, count in counts.items()])
    authorised = st.checkbox("I am authorised to import these beneficiary records.")
    if st.button("Import validated rows into My records", disabled=not rows or not authorised, type="primary"):
        report = intake.save_csv(view.store, upload.name, content)
        if report["already_imported"]:
            st.info("This file already exists in My records.")
        else:
            st.success(f'{report["accepted"]} imported · {report["skipped"]} skipped.')
            if report["issues"]:
                table(report["issues"])
