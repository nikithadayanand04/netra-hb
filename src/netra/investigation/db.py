"""SQLite connections, session authentication and authorization."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time

from .schema import MIGRATIONS

ROOT = Path(__file__).resolve().parents[3]
SESSION_SECONDS = 8 * 60 * 60
ROLES = ("admin", "analyst", "viewer")
USERNAME = re.compile(r"[a-z0-9_.-]{3,48}")


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _password(value, salt=None):
    salt = salt or secrets.token_hex(16)
    derived = hashlib.scrypt(value.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return salt + "$" + derived.hex()


@dataclass(frozen=True)
class Actor:
    id: int
    name: str
    role: str


class Database:
    def __init__(self, path=None):
        self.path = Path(path or os.environ.get("NETRA_DB") or ROOT / "data" / "investigation" / "netra.sqlite3")
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            descriptor = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(descriptor)
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("BEGIN IMMEDIATE")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > len(MIGRATIONS):
                raise RuntimeError("This database was created by a newer NETRA version.")
            for index, migration in enumerate(MIGRATIONS[version:], start=version + 1):
                statement = ""
                for line in migration.splitlines(keepends=True):
                    statement += line
                    if sqlite3.complete_statement(statement):
                        conn.execute(statement)
                        statement = ""
                conn.execute(f"PRAGMA user_version={index}")

    @contextmanager
    def connect(self, write=False):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def audit(conn, actor, action, resource, object_id=None, case_id=None):
        conn.execute("INSERT INTO audits(actor,action,resource,object_id,case_id,created) VALUES(?,?,?,?,?,?)",
                     (actor, action, resource, object_id, case_id, now()))

    @staticmethod
    def actor(conn, token, write=False, admin=False):
        row = conn.execute(
            """SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id
               WHERE s.token=? AND s.expires>? AND u.active=1""",
            (_digest(token) if token else "", int(time.time())),
        ).fetchone()
        if row is None:
            raise PermissionError("Sign in to the investigation workspace.")
        actor = Actor(row["id"], row["username"], row["role"])
        if (admin and actor.role != "admin") or (write and actor.role == "viewer"):
            raise PermissionError("Your role does not allow this operation.")
        return actor

    @staticmethod
    def access_sql(table, actor, alias=None):
        if table not in ("cases", "datasets"):
            raise ValueError("Unknown resource.")
        alias = alias or table
        if actor.role == "admin":
            return f"{alias}." + ("removed=0" if table == "cases" else "archived=0"), ()
        state = "removed" if table == "cases" else "archived"
        return (f"""{alias}.{state}=0 AND ({alias}.demo=1 OR {alias}.owner=? OR EXISTS (
                     SELECT 1 FROM grants WHERE resource=? AND object_id={alias}.id AND user_id=?))""",
                (actor.id, table, actor.id))

    def resource(self, conn, actor, table, identifier, edit=False):
        scope, values = self.access_sql(table, actor)
        columns = {"cases": "*", "datasets": "id,owner,name,source,version,filename,sha,quality,created,archived,demo"}
        row = conn.execute(f"SELECT {columns[table]} FROM {table} WHERE id=? AND {scope}",
                           (identifier, *values)).fetchone()
        if row is None or (edit and (row["demo"] or (actor.role != "admin" and row["owner"] != actor.id))):
            raise PermissionError("This resource is unavailable for this operation. The bundled demo library is read-only.")
        return row

    @staticmethod
    def _user_values(name, password, role):
        name = name.strip().lower()
        if not USERNAME.fullmatch(name):
            raise ValueError("Use 3–48 letters, digits, dots, dashes or underscores for a username.")
        if not 12 <= len(password) <= 256:
            raise ValueError("Use a password of 12–256 characters.")
        if role not in ROLES:
            raise ValueError("Unknown role.")
        return name, _password(password), role

    def needs_setup(self):
        with self.connect() as conn:
            return conn.execute("SELECT 1 FROM users WHERE id >= 0 LIMIT 1").fetchone() is None

    def bootstrap(self, name, password):
        values = self._user_values(name, password, "admin")
        with self.connect(write=True) as conn:
            if conn.execute("SELECT 1 FROM users WHERE id >= 0 LIMIT 1").fetchone():
                raise PermissionError("An administrator already exists.")
            identifier = conn.execute("INSERT INTO users(username,password,role) VALUES(?,?,?)", values).lastrowid
            self.audit(conn, values[0], "bootstrap", "user", identifier)

    def login(self, name, password):
        name = name.strip().lower()
        password = password if len(password) <= 256 else ""
        with self.connect(write=True) as conn:
            identifier = _digest(name[:48])
            timestamp = int(time.time())
            conn.execute("DELETE FROM login_attempts WHERE since<=?", (timestamp - 60,))
            record = conn.execute("SELECT count FROM login_attempts WHERE key=?", (identifier,)).fetchone()
            if record and record["count"] >= 8:
                raise PermissionError("Too many attempts. Try again in one minute.")
            user = conn.execute("SELECT * FROM users WHERE username=? AND active=1", (name,)).fetchone()
            stored = user["password"] if user else ("0" * 32 + "$" + "0" * 128)
            valid = hmac.compare_digest(stored, _password(password, stored.split("$")[0]))
            if valid and user:
                token = secrets.token_urlsafe(32)
                conn.execute("DELETE FROM sessions WHERE expires<=?", (int(time.time()),))
                conn.execute("INSERT INTO sessions VALUES(?,?,?)",
                             (_digest(token), user["id"], int(time.time()) + SESSION_SECONDS))
                conn.execute("DELETE FROM login_attempts WHERE key=?", (identifier,))
                self.audit(conn, name, "login", "user", user["id"])
                return token
            conn.execute("""INSERT INTO login_attempts VALUES(?,1,?) ON CONFLICT(key)
                            DO UPDATE SET count=count+1""", (identifier, timestamp))
            self.audit(conn, "anonymous", "login_failed", "session")
        raise PermissionError("The username or password is incorrect.")

    def identity(self, token):
        with self.connect() as conn:
            return self.actor(conn, token)

    def logout(self, token):
        with self.connect(write=True) as conn:
            actor = self.actor(conn, token)
            conn.execute("DELETE FROM sessions WHERE token=?", (_digest(token),))
            self.audit(conn, actor.name, "logout", "user", actor.id)

    def accounts(self, token):
        with self.connect() as conn:
            self.actor(conn, token, admin=True)
            return [dict(row) for row in conn.execute("SELECT id,username,role,active FROM users WHERE id >= 0 ORDER BY username")]

    def add_account(self, token, name, password, role):
        values = self._user_values(name, password, role)
        with self.connect(write=True) as conn:
            actor = self.actor(conn, token, admin=True)
            try:
                identifier = conn.execute("INSERT INTO users(username,password,role) VALUES(?,?,?)", values).lastrowid
            except sqlite3.IntegrityError as exc:
                raise ValueError("That username is already in use.") from exc
            self.audit(conn, actor.name, "account_created", "user", identifier)

    def change_account(self, token, user_id, role, active):
        if role not in ROLES:
            raise ValueError("Unknown role.")
        with self.connect(write=True) as conn:
            actor = self.actor(conn, token, admin=True)
            if user_id == actor.id:
                raise ValueError("Use another administrator to change your own role or access.")
            result = conn.execute("UPDATE users SET role=?, active=? WHERE id=? AND id >= 0", (role, int(active), user_id))
            if not result.rowcount:
                raise ValueError("Account not found.")
            conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
            self.audit(conn, actor.name, "permission_changed", "user", user_id)

    def removed_resources(self, token):
        with self.connect() as conn:
            self.actor(conn, token, admin=True)
            return {
                "cases": [dict(row) for row in conn.execute("SELECT id,title AS name FROM cases WHERE removed=1 ORDER BY id DESC LIMIT 500")],
                "datasets": [dict(row) for row in conn.execute("""SELECT id,name || ' v' || version AS name FROM datasets
                                                                  WHERE archived=1 ORDER BY id DESC LIMIT 500""")],
            }

    def restore(self, token, resource, identifier):
        flags = {"cases": "removed", "datasets": "archived"}
        if resource not in flags:
            raise ValueError("Unknown resource.")
        field = flags[resource]
        with self.connect(write=True) as conn:
            actor = self.actor(conn, token, admin=True)
            fixed = conn.execute(f"UPDATE {resource} SET {field}=0 WHERE id=? AND {field}=1", (identifier,))
            if not fixed.rowcount:
                raise ValueError("Removed resource is unavailable.")
            self.audit(conn, actor.name, "resource_restored", resource, identifier,
                       identifier if resource == "cases" else None)

    def grant(self, token, resource, identifier, user_id, enabled):
        with self.connect(write=True) as conn:
            actor = self.actor(conn, token, admin=True)
            self.resource(conn, actor, resource, identifier)
            if conn.execute("SELECT 1 FROM users WHERE id=? AND active=1", (user_id,)).fetchone() is None:
                raise ValueError("Select an active account.")
            if enabled:
                conn.execute("INSERT OR IGNORE INTO grants VALUES(?,?,?)", (resource, identifier, user_id))
            else:
                conn.execute("DELETE FROM grants WHERE resource=? AND object_id=? AND user_id=?",
                             (resource, identifier, user_id))
            self.audit(conn, actor.name, "access_granted" if enabled else "access_revoked", resource, identifier,
                       identifier if resource == "cases" else None)
