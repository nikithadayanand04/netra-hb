"""Entry point for the NETRA Hb community screening workspace."""

import os
import sqlite3

import streamlit as st

from netra.anaemia import explain, intake, rules
from netra.anaemia.store import Store
from netra.investigation.db import Database

from . import dashboard, field
from .shared import PAGES, View, mode_changed, stylesheet, title

VIEWS = {
    "today": dashboard.today, "visits": field.visits, "people": field.people, "screen": field.screen,
    "results": field.results, "care": field.care, "daily": dashboard.daily, "analytics": dashboard.analytics,
    "talk": dashboard.talk, "data": dashboard.settings,
}


@st.cache_resource
def database(path):
    return Database(path)


def sign_in(db):
    token = st.session_state.get("hb_session")
    if token:
        try:
            return token, db.identity(token)
        except PermissionError:
            for key in list(st.session_state):
                if key.startswith("hb_"):
                    del st.session_state[key]
            st.warning("Your session ended. Sign in again.")
    st.html('<section class="asha-heading"><div class="asha-brand">NETRA <span>Hb</span></div>'
            '<h1>Anaemia screening</h1><p>Record household visits, explain blood Hb results, and plan follow-up.</p></section>')
    first = db.needs_setup()
    with st.form("hb-login", clear_on_submit=True, width=500):
        st.subheader("Create an administrator account" if first else "Sign in")
        if first:
            st.caption("Set up this local installation with a username and a password of at least 12 characters. The classroom data opens on sign-in.")
        username = st.text_input("Username", max_chars=48)
        password = st.text_input("Password", type="password", max_chars=256)
        if st.form_submit_button("Create account and open NETRA" if first else "Sign in", type="primary"):
            try:
                if first:
                    db.bootstrap(username, password)
                st.session_state["hb_session"] = db.login(username, password)
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))
    st.page_link("pages/1_Screen.py", label="Open photo screening research demo", icon=":material/science:")
    st.stop()


def run():
    st.set_page_config(page_title="NETRA Hb · Anaemia Screening", page_icon=":material/bloodtype:", layout="wide",
                       initial_sidebar_state="collapsed")
    stylesheet()
    db = database(os.getenv("NETRA_DB"))
    token, actor = sign_in(db)
    lang = st.segmented_control("Patient language", list(explain.LANGUAGES), default="en",
                               format_func=explain.LANGUAGES.get, required=True, key="hb_lang")
    demo = st.segmented_control("Workspace", ("Demo data", "My records"),
                                default=None if "hb_mode" in st.session_state else "Demo data",
                                required=True, key="hb_mode", on_change=mode_changed) == "Demo data"
    if demo:
        with st.spinner("Loading the rural anaemia classroom examples…"):
            intake.ensure_demo(db)
        st.info("Demo data · eight synthetic rural India Hb datasets. Select My records for private entry.")
    else:
        st.caption(f"{actor.name} · signed in · saved to local storage")
    view = View(Store(db, token, demo), db, actor, lang)
    target = st.session_state.pop("hb_redirect", None)
    if target:
        st.session_state["hb_nav"] = target
    page = st.selectbox("Go to", list(PAGES), key="hb_nav", format_func=view.page,
                        index=None if "hb_nav" in st.session_state else 0) or "today"
    title(view, page)
    try:
        VIEWS[page](view)
    except (ValueError, PermissionError) as exc:
        st.error(str(exc))
    except sqlite3.OperationalError:
        st.error("The local database is temporarily busy. Retry after a moment.")
    with st.sidebar:
        st.caption("NETRA Hb · ASHA workspace")
        st.page_link("pages/1_Screen.py", label="Photo screening research demo", icon=":material/science:")
        st.page_link("pages/4_About.py", label="About the research")


if __name__ == "__main__":
    run()
