"""Entry point for the NETRA Hb community screening workspace."""

import os
import sqlite3

import streamlit as st

import guide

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
            st.session_state["hb_session_ended"] = True
    first = db.needs_setup()
    st.html('<style>.stApp {background: #1C080B !important;} '
            '.stApp [data-testid="stAppViewContainer"], .stApp [data-testid="stMain"], .stApp [data-testid="stHeader"], '
            '.stApp [data-testid="stBottom"] > div {background: transparent !important;} '
            '.stApp [data-testid="stAppViewContainer"] {position: relative; z-index: 0;} '
            '.stApp .stMainBlockContainer {max-width: 1280px;}</style>')
    st.html(guide.video_bg("blood_cells", "nh-page-video"))
    hero = st.container(key="hb_welcome_hero")
    left, right = hero.columns([1.1, 1], gap="large", vertical_alignment="center")
    with left:
        st.html('<p class="nh-welcome-kicker">NETRA HB · ANAEMIA SCREENING</p>'
                '<h1 class="nh-welcome-title">A blood test confirms anaemia. <em>Netra-Hb</em> helps decide who needs one.</h1>'
                '<p class="nh-welcome-lede">Photograph the inner eyelid, nail bed or palm. The app reads the colour and '
                'tells the health worker whether to refer the child for a blood Hb test.</p>')
        with st.container(horizontal=True, gap="small", key="hb_welcome_actions"):
            st.page_link("pages/1_Screen.py", label="Screen a child", icon=":material/photo_camera:")
            st.page_link("pages/4_About.py", label="What is anaemia?", icon=":material/info:")
        with st.expander("ASHA workspace · " + ("create the administrator account" if first else "sign in"),
                         expanded=bool(st.session_state.get("hb_session_ended"))):
            with st.form("hb-login", clear_on_submit=True, border=False):
                if first:
                    st.caption("Set up this local installation with a username and a password of at least 12 characters. "
                               "The demo data opens on sign-in.")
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
    with right:
        st.html(guide.hero_collage())
    st.stop()


def run():
    st.set_page_config(page_title="NETRA Hb · Anaemia Screening", page_icon=":material/bloodtype:", layout="wide",
                       initial_sidebar_state="collapsed")
    stylesheet()
    db = database(os.getenv("NETRA_DB"))
    token, actor = sign_in(db)
    with st.container(horizontal=True, gap="small", key="hb_site_nav"):
        st.page_link("pages/1_Screen.py", label="Photo screening", icon=":material/photo_camera:")
        st.page_link("pages/2_Results.py", label="Results", icon=":material/bar_chart:")
        st.page_link("pages/3_Insights.py", label="Insights", icon=":material/lightbulb:")
        st.page_link("pages/4_About.py", label="About", icon=":material/info:")
    lang = st.segmented_control("Patient language", list(explain.LANGUAGES), default="en",
                               format_func=explain.LANGUAGES.get, required=True, key="hb_lang")
    demo = st.segmented_control("Workspace", ("Demo data", "My records"),
                                default=None if "hb_mode" in st.session_state else "Demo data",
                                required=True, key="hb_mode", on_change=mode_changed) == "Demo data"
    if demo:
        with st.spinner("Loading the demo records…"):
            intake.ensure_demo(db)
        st.info("Demo data · example records for practice. Select My records for your own entries.")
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


if __name__ == "__main__":
    run()
