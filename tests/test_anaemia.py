"""Official threshold boundaries, local field workflow and classroom data."""

from datetime import timedelta
from io import BytesIO
from pathlib import Path
import json

import pytest

from netra.anaemia import explain, intake, rules
from netra.anaemia.store import CARE, Filter, Store
from netra.investigation.db import Database

PASSWORD = "local-test-passphrase"
BASE = dict(unit="g/dL", method=rules.METHODS[0], age=264, sex="Female", context=rules.CONTEXTS[0],
            altitude=100, smoking="No")


@pytest.mark.parametrize(("age", "sex", "context", "trimester", "months", "cutoffs"), [
    (6, "Female", "Unknown", None, None, (105, 95, 70)),
    (23, "Male", "Not applicable", None, None, (105, 95, 70)),
    (24, "Female", "Unknown", None, None, (110, 100, 70)),
    (59, "Male", "Not applicable", None, None, (110, 100, 70)),
    (60, "Female", "Unknown", None, None, (115, 110, 80)),
    (143, "Male", "Not applicable", None, None, (115, 110, 80)),
    (144, "Female", rules.CONTEXTS[0], None, None, (120, 110, 80)),
    (179, "Male", "Not applicable", None, None, (120, 110, 80)),
    (180, "Male", "Not applicable", None, None, (130, 110, 80)),
    (790, "Female", rules.CONTEXTS[0], None, None, (120, 110, 80)),
    (240, "Female", "Pregnant", 1, None, (110, 100, 70)),
    (240, "Female", "Pregnant", 2, None, (105, 95, 70)),
    (240, "Female", "Pregnant", 3, None, (110, 100, 70)),
    (240, "Female", "Early lactation", None, 5, (120, 110, 80)),
])
def test_three_boundaries(age, sex, context, trimester, months, cutoffs):
    kwargs = BASE | dict(age=age, sex=sex, context=context, trimester=trimester, lactation_months=months)
    normal, mild, moderate = cutoffs
    for value, expected in ((normal, 0), (normal - .1, 1), (mild, 1), (mild - .1, 2),
                            (moderate, 2), (moderate - .1, 3)):
        in_l = rules.classify(value=str(value), **(kwargs | {"unit": "g/L"}))
        in_dl = rules.classify(value=f"{value / 10:.2f}", **kwargs)
        assert in_l.classification == in_dl.classification == rules.CLASSES[expected]
        assert in_l.threshold_gl == normal
        assert "2026" in in_l.guideline


@pytest.mark.parametrize("change", [
    {"age": 5}, {"age": 792}, {"age": None}, {"sex": "Unknown"}, {"context": "Unknown"},
    {"context": "Pregnant"}, {"context": "Pregnant", "trimester": True},
    {"context": "Early lactation", "lactation_months": None},
    {"context": "Early lactation", "lactation_months": 2, "profile_id": "who-2024"},
    {"quality_confirmed": False}, {"quality_confirmed": "false"}, {"smoking": "Unknown"},
    {"method": rules.METHODS[-1]}, {"altitude": None}, {"altitude": 5000},
])
def test_missing_or_unsupported_context_holds_result_for_review(change):
    result = rules.classify(value="11.4", **(BASE | change))
    assert result.classification == "Needs review" and result.reason


@pytest.mark.parametrize(("value", "unit"), [("11.4", "mg/dL"), ("120", "g/dL"), ("11.0", "g/L-unit"),
                                              ("", "g/dL"), ("nan", "g/dL"), ("0.1", "g/dL"), ("10,5", "g/dL")])
def test_invalid_numeric_entries(value, unit):
    with pytest.raises(ValueError):
        rules.hb_value(value, unit)


def test_altitude_smoking_and_source():
    result = rules.classify(value="12.6", **(BASE | dict(altitude=600, smoking="1–9 cigarettes/day")))
    assert result.classification == "Mild anaemia" and result.correction_gl == 7
    assert result.adjusted_gl == "119.0" and result.measured_gl == "126.0"
    assert rules.classify(value="", **BASE).classification == "Pending"
    with pytest.raises(ValueError):
        rules.classify(value="11", **(BASE | {"profile_id": "unsupported"}))
    assert rules.classify(value="11", **(BASE | {"profile_id": "who-2024"})).source == rules.WHO


@pytest.fixture
def db(tmp_path):
    repo = Database(tmp_path / "hb.sqlite")
    repo.bootstrap("asha_admin", PASSWORD)
    return repo, repo.login("asha_admin", PASSWORD)


def _person(store, name="Fictional classroom person", code="QA-1"):
    return store.save_person(dict(name=name, code=code, area="Test village", household="HOUSE-1", sex="Female",
                                  age_months=280, age_as_of=rules.today(), acknowledgement=True))


def _measure(hb="10.2", **extra):
    day = rules.today()
    return {"event_day": day, "measured_day": day, "raw_value": hb, "unit": "g/dL",
            "method": rules.METHODS[0], "context": rules.CONTEXTS[0], "altitude": 100, "smoking": "No",
            "quality_confirmed": True, "household_visit": True, **extra}


def test_field_workflow_daily_tally_and_permission(db):
    repo, token = db
    store = Store(repo, token, False)
    person = _person(store)
    assert store.people("QA-1")[0]["id"] == person
    with pytest.raises(ValueError, match="duplicate"):
        _person(store, code="QA-DUPLICATE")
    no_contact = store.visit("Test village", "HOUSE-2", rules.today(), "No one home")
    assert store.visit("Test village", "HOUSE-2", rules.today(), "No one home") == no_contact
    draft = store.save_screen(person, _measure(""), draft=True)
    assert store.screen(draft)["classification"] == "Pending"
    measured = store.save_screen(person, _measure(), identifier=draft)
    assert measured == draft and store.screen(measured)["classification"] == "Moderate anaemia"
    with pytest.raises(ValueError):
        store.save_screen(person, _measure("12.3"), identifier=draft)
    with pytest.raises(ValueError, match="matching measurement"):
        store.save_screen(person, _measure("102", unit="g/L"))
    repeat = store.save_screen(person, _measure("12", repeat=True))
    assert store.screen(repeat)["classification"] == rules.CLASSES[0]
    store.set_counselled(measured)
    day = rules.today()
    care = dict(referral_status="Referred", destination="Test PHC", referred_day=day, follow_status="Due",
                due_day=day + timedelta(days=7), treatment_status=CARE[1], decision_day=day,
                decision_source="Test clinician register", notes="Return with test slip")
    store.save_care(measured, care)
    assert store.screen(measured)["counselled"] == 1
    totals, homes = store.daily(day)
    assert totals["Households visited"] == 2 and len(homes) == 2
    assert totals["People screened"] == 1 and totals[rules.CLASSES[0]] == 1
    assert totals["People referred"] == totals["Clinician-documented treatment decisions"] == 1
    assert len(store.aggregates(Filter(area="Test village"))) == 2
    assert "name" not in store.aggregates()[0]
    assert len(store.aggregates(Filter(classification=rules.CLASSES[0]))) == 1
    assert store.events(measured)
    repo.add_account(token, "other_worker", PASSWORD, "analyst")
    other = Store(repo, repo.login("other_worker", PASSWORD), False)
    assert other.rows() == []
    with pytest.raises(PermissionError):
        other.screen(measured)
    record = _person(other)
    reading = other.save_screen(record, _measure())
    other.save_care(reading, care)
    assert other.screen(reading)["treatment_status"] == CARE[0]


def test_screen_date_uses_age_at_measurement_and_idempotency(db):
    repo, token = db
    s = Store(repo, token, False)
    p = s.save_person(dict(name="Child QA", area="Test area", household="QH12", sex="Male", age_months=24,
                           age_as_of=rules.today(), acknowledgement=True))
    entry = _measure("10.7", measured_day=rules.today() - timedelta(days=1), request_key="previous-age")
    sid = s.save_screen(p, entry)
    assert s.screen(sid)["classification"] == rules.CLASSES[0]
    assert s.save_screen(p, entry) == sid


def test_eight_datasets_demo_and_import(db):
    repo, token = db
    intake.ensure_demo(repo)
    intake.ensure_demo(repo)
    demo = Store(repo, token, True)
    assert len(demo.imports()) == 8 and len(demo.aggregates()) == 904
    assert len(demo.dimensions()) == 8
    tally, _ = demo.daily(demo.latest())
    assert all(tally[key] > 0 for key in ("Households visited", "People screened", "Low Hb / needs assessment",
                                           "Clinician-documented treatment decisions", "People referred"))
    assert not Store(repo, token, False).rows()
    with pytest.raises(PermissionError):
        _person(demo)
    content = next(iter(intake.ASSETS.glob("*.csv"))).read_bytes()
    private = Store(repo, token, False)
    valid, issues = intake.parse(content)
    assert not issues and len(valid) == 113
    saved = intake.save_csv(private, "example.csv", content)
    assert saved["accepted"] == 113
    assert intake.save_csv(private, "a-copy.csv", content)["already_imported"]
    assert len(demo.aggregates()) == 904


def test_offline_assistant_stays_with_vetted_content():
    result = rules.classify(value="7", **BASE).export()
    for lang in explain.LANGUAGES:
        assert explain.result_script(result, lang)
    content, link = explain.answer("What medicine and how many tablets?", result, "en")
    assert "health team" in content and "dosage" not in content and link.startswith("https://")
    assert explain.answer("iron rich foods diet", None, "en")[1] == rules.WHO_EDUCATION
    assert explain.answer("zxqwxz", None, "hi")[0] is None


def test_patient_report_can_be_read():
    from anaemia.shared import pdf
    from pypdf import PdfReader

    content = pdf("NETRA patient result", [("Result", "Moderate anaemia"), ("Hb", "10.2 g/dL"), ("Source", rules.WHO)])
    assert "10.2 g/dL" in PdfReader(BytesIO(content)).pages[0].extract_text()


def test_streamlit_all_demo_pages(db, monkeypatch):
    from streamlit.testing.v1 import AppTest

    repo, token = db
    monkeypatch.setenv("NETRA_DB", str(repo.path))
    root = Path(__file__).resolve().parents[1]
    app = AppTest.from_file(str(root / "app" / "Home.py"), default_timeout=30)
    app.session_state["hb_session"] = token
    app.run()
    assert not app.exception and not app.error
    assert app.metric[0].value == "32"
    for page in ("visits", "people", "screen", "results", "care", "daily", "analytics", "talk", "data"):
        app.selectbox(key="hb_nav").set_value(page).run()
        assert not app.exception and not app.error, (page, app.exception, app.error)


def test_api_classification_and_auth(db):
    from threading import Thread
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen

    from netra.anaemia.api import make_server

    repo, token = db
    with make_server(repo, 0) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        address = f"http://127.0.0.1:{server.server_port}"
        try:
            with pytest.raises(HTTPError) as blocked:
                urlopen(address + "/api/summary")
            assert blocked.value.code == 403
            auth = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
            body = json.dumps(BASE | {"value": "10.2", "quality_confirmed": True}).encode()
            with urlopen(Request(address + "/api/classify", data=body, headers=auth)) as response:
                assert json.load(response)["data"]["classification"] == "Moderate anaemia"
            with urlopen(Request(address + "/api/summary?mode=demo", headers=auth)) as response:
                assert json.load(response)["screens"] == 904
        finally:
            server.shutdown()
            thread.join(5)
