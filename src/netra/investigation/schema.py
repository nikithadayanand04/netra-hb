"""Versioned schema for the local investigation workspace."""

from ..anaemia.schema import MIGRATION as ANAEMIA_MIGRATION

MIGRATIONS = (
    """
    CREATE TABLE users (
        id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, password TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('admin','analyst','viewer')), active INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE sessions (
        token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
        expires INTEGER NOT NULL
    );
    CREATE TABLE datasets (
        id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users(id), name TEXT NOT NULL,
        source TEXT NOT NULL, version INTEGER NOT NULL, filename TEXT NOT NULL, sha TEXT NOT NULL,
        quality TEXT NOT NULL, original BLOB NOT NULL, created TEXT NOT NULL,
        UNIQUE(owner,name,version)
    );
    CREATE TABLE incidents (
        id INTEGER PRIMARY KEY, dataset_id INTEGER NOT NULL REFERENCES datasets(id),
        row_no INTEGER NOT NULL, event_date TEXT NOT NULL, category TEXT NOT NULL, region TEXT NOT NULL,
        description TEXT NOT NULL, latitude REAL, longitude REAL, UNIQUE(dataset_id,row_no)
    );
    CREATE TABLE cases (
        id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users(id), title TEXT NOT NULL,
        category TEXT NOT NULL, description TEXT NOT NULL, status TEXT NOT NULL, review TEXT NOT NULL,
        created TEXT NOT NULL, updated TEXT NOT NULL
    );
    CREATE TABLE case_items (
        id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id), kind TEXT NOT NULL,
        title TEXT NOT NULL, status TEXT NOT NULL, assignee TEXT NOT NULL, actor TEXT NOT NULL,
        created TEXT NOT NULL, updated TEXT NOT NULL
    );
    CREATE TABLE case_records (
        case_id INTEGER NOT NULL REFERENCES cases(id), incident_id INTEGER NOT NULL REFERENCES incidents(id),
        PRIMARY KEY(case_id,incident_id)
    );
    CREATE TABLE grants (
        resource TEXT NOT NULL CHECK(resource IN ('cases','datasets')), object_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL REFERENCES users(id), PRIMARY KEY(resource,object_id,user_id)
    );
    CREATE TABLE evidence (
        id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id),
        owner INTEGER NOT NULL REFERENCES users(id), label TEXT NOT NULL, category TEXT NOT NULL,
        description TEXT NOT NULL, source TEXT NOT NULL, filename TEXT NOT NULL, media_type TEXT NOT NULL,
        size INTEGER NOT NULL, sha TEXT NOT NULL, original BLOB NOT NULL,
        version INTEGER NOT NULL, review TEXT NOT NULL DEFAULT 'Pending', integrity TEXT NOT NULL DEFAULT 'Unverified',
        created TEXT NOT NULL, UNIQUE(case_id,label,version)
    );
    CREATE TABLE documents (
        id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id),
        evidence_id INTEGER REFERENCES evidence(id), owner INTEGER NOT NULL REFERENCES users(id),
        filename TEXT NOT NULL, sha TEXT NOT NULL, original BLOB NOT NULL,
        text TEXT NOT NULL, language TEXT NOT NULL, kind TEXT NOT NULL, extraction TEXT NOT NULL,
        review TEXT NOT NULL DEFAULT 'Pending', created TEXT NOT NULL, UNIQUE(case_id,sha)
    );
    CREATE TABLE relationships (
        id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id),
        from_entity TEXT NOT NULL, to_entity TEXT NOT NULL, relation TEXT NOT NULL,
        basis TEXT NOT NULL CHECK(basis IN ('Direct','Inferred')), provenance TEXT NOT NULL,
        evidence_id INTEGER REFERENCES evidence(id), document_id INTEGER REFERENCES documents(id),
        confidence TEXT NOT NULL, review TEXT NOT NULL DEFAULT 'Pending', created TEXT NOT NULL
    );
    CREATE TABLE audits (
        id INTEGER PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL, resource TEXT NOT NULL,
        object_id INTEGER, case_id INTEGER, created TEXT NOT NULL
    );
    CREATE TRIGGER audit_no_update BEFORE UPDATE ON audits BEGIN
        SELECT RAISE(ABORT, 'audit events are append-only');
    END;
    CREATE TRIGGER audit_no_delete BEFORE DELETE ON audits BEGIN
        SELECT RAISE(ABORT, 'audit events are append-only');
    END;
    CREATE TABLE anomaly_reviews (
        owner INTEGER NOT NULL REFERENCES users(id), scope TEXT NOT NULL, period TEXT NOT NULL,
        method TEXT NOT NULL, status TEXT NOT NULL, updated TEXT NOT NULL,
        PRIMARY KEY(owner,scope,period,method)
    );
    CREATE TABLE conversations (
        id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users(id),
        question TEXT NOT NULL, answer TEXT NOT NULL, sources TEXT NOT NULL, created TEXT NOT NULL
    );
    CREATE TABLE search_history (
        id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users(id), query TEXT NOT NULL,
        mode TEXT NOT NULL, created TEXT NOT NULL
    );
    CREATE INDEX idx_incident_scope ON incidents(dataset_id,event_date,category,region);
    CREATE INDEX idx_incident_date ON incidents(event_date);
    CREATE INDEX idx_case_owner ON cases(owner,status,updated);
    CREATE INDEX idx_case_timeline ON audits(case_id,id);
    CREATE INDEX idx_case_items ON case_items(case_id,kind);
    CREATE INDEX idx_doc_case ON documents(case_id,id);
    CREATE INDEX idx_relationship_case ON relationships(case_id,created);
    CREATE INDEX idx_evidence_case ON evidence(case_id,id);
    CREATE INDEX idx_audit_actor ON audits(actor,id);
    CREATE INDEX idx_conversation_owner ON conversations(owner,id);
    CREATE INDEX idx_search_owner ON search_history(owner,id);
    """,
    """
    ALTER TABLE datasets ADD COLUMN archived INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE incidents ADD COLUMN event_hour INTEGER;
    ALTER TABLE incidents ADD COLUMN subcategory TEXT NOT NULL DEFAULT '';
    ALTER TABLE cases ADD COLUMN priority TEXT NOT NULL DEFAULT 'Normal';
    ALTER TABLE cases ADD COLUMN assigned TEXT NOT NULL DEFAULT '';
    ALTER TABLE cases ADD COLUMN tags TEXT NOT NULL DEFAULT '';
    ALTER TABLE cases ADD COLUMN removed INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE documents ADD COLUMN corrections TEXT NOT NULL DEFAULT '';
    ALTER TABLE conversations ADD COLUMN security TEXT NOT NULL DEFAULT '{}';
    """,
    """
    ALTER TABLE datasets ADD COLUMN diagnostics TEXT NOT NULL DEFAULT '[]';
    CREATE TABLE document_records (
        document_id INTEGER NOT NULL REFERENCES documents(id), incident_id INTEGER NOT NULL REFERENCES incidents(id),
        PRIMARY KEY(document_id,incident_id)
    );
    CREATE TABLE login_attempts (key TEXT PRIMARY KEY, count INTEGER NOT NULL, since INTEGER NOT NULL);
    """,
    """
    ALTER TABLE datasets ADD COLUMN demo INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE cases ADD COLUMN demo INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE conversations ADD COLUMN demo INTEGER;
    ALTER TABLE search_history ADD COLUMN demo INTEGER;
    CREATE TABLE demo_installation (id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL);
    """,
    ANAEMIA_MIGRATION,
)
