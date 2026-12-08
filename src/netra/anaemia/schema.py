"""Anaemia screening storage. Realm boundaries separate signed-in workers and the demo."""

MIGRATION = """
CREATE TABLE hb_people (
    id INTEGER PRIMARY KEY, realm TEXT NOT NULL, code TEXT NOT NULL, name TEXT NOT NULL,
    area TEXT NOT NULL, household TEXT NOT NULL, dob TEXT, age_months INTEGER, age_as_of TEXT NOT NULL,
    sex TEXT NOT NULL, acknowledgement INTEGER NOT NULL, created TEXT NOT NULL,
    UNIQUE(realm, code), UNIQUE(realm,id)
);
CREATE TABLE hb_visits (
    id INTEGER PRIMARY KEY, realm TEXT NOT NULL, area TEXT NOT NULL, household TEXT NOT NULL,
    day TEXT NOT NULL, outcome TEXT NOT NULL, worker TEXT NOT NULL, created TEXT NOT NULL,
    UNIQUE(realm,area,household,day), UNIQUE(realm,id)
);
CREATE TABLE hb_screens (
    id INTEGER PRIMARY KEY, realm TEXT NOT NULL, person_id INTEGER NOT NULL, visit_id INTEGER,
    request_key TEXT NOT NULL, event_day TEXT NOT NULL, measured_day TEXT, area TEXT NOT NULL,
    raw_value TEXT NOT NULL, unit TEXT NOT NULL, method TEXT NOT NULL, device TEXT NOT NULL,
    worker TEXT NOT NULL, status TEXT NOT NULL, classification TEXT NOT NULL, measured_gl REAL,
    profile TEXT NOT NULL, context TEXT NOT NULL, result TEXT NOT NULL, notes TEXT NOT NULL,
    repeat INTEGER NOT NULL, counselled INTEGER NOT NULL, source TEXT NOT NULL, updated TEXT NOT NULL,
    UNIQUE(realm,request_key), UNIQUE(realm,id),
    FOREIGN KEY(realm,person_id) REFERENCES hb_people(realm,id),
    FOREIGN KEY(realm,visit_id) REFERENCES hb_visits(realm,id)
);
CREATE TABLE hb_care (
    realm TEXT NOT NULL, screen_id INTEGER NOT NULL, destination TEXT NOT NULL, referred_day TEXT,
    referral_status TEXT NOT NULL, due_day TEXT, follow_status TEXT NOT NULL,
    treatment_status TEXT NOT NULL, decision_day TEXT, decision_source TEXT NOT NULL, notes TEXT NOT NULL,
    updated TEXT NOT NULL, PRIMARY KEY(realm,screen_id),
    FOREIGN KEY(realm,screen_id) REFERENCES hb_screens(realm,id)
);
CREATE TABLE hb_treatment_log (
    realm TEXT NOT NULL, screen_id INTEGER NOT NULL, decision_day TEXT NOT NULL,
    status TEXT NOT NULL, source TEXT NOT NULL,
    PRIMARY KEY(realm,screen_id,decision_day,status),
    FOREIGN KEY(realm,screen_id) REFERENCES hb_screens(realm,id)
);
CREATE TABLE hb_events (
    id INTEGER PRIMARY KEY, realm TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
    object_id INTEGER, details TEXT NOT NULL, created TEXT NOT NULL
);
CREATE TRIGGER hb_events_no_update BEFORE UPDATE ON hb_events BEGIN
    SELECT RAISE(ABORT, 'Hb audit events are append-only');
END;
CREATE TRIGGER hb_events_no_delete BEFORE DELETE ON hb_events BEGIN
    SELECT RAISE(ABORT, 'Hb audit events are append-only');
END;
CREATE TABLE hb_imports (
    id INTEGER PRIMARY KEY, realm TEXT NOT NULL, filename TEXT NOT NULL, digest TEXT NOT NULL,
    accepted INTEGER NOT NULL, skipped INTEGER NOT NULL, created TEXT NOT NULL, UNIQUE(realm,digest)
);
CREATE TABLE hb_demo (id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL);
CREATE INDEX hb_screen_history ON hb_screens(realm,person_id,event_day);
CREATE INDEX hb_screen_scope ON hb_screens(realm,event_day,area,status);
CREATE INDEX hb_care_due ON hb_care(realm,due_day,follow_status);
CREATE INDEX hb_visits_day ON hb_visits(realm,day,area);
CREATE INDEX hb_events_scope ON hb_events(realm,id);
"""
