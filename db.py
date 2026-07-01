"""SQLite storage for Provenance Guard.

Two tables:
  - content:   the current state of each submission (status can change on appeal)
  - audit_log: an append-only record of every decision and appeal event
"""

import json
import os
import sqlite3
from datetime import datetime, timezone

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.db")


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def now_iso():
    """UTC timestamp, e.g. 2025-04-01T14:32:10.123Z."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + \
        f"{datetime.now(timezone.utc).microsecond // 1000:03d}Z"


def init_db():
    conn = _connect()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS content (
            content_id     TEXT PRIMARY KEY,
            creator_id     TEXT NOT NULL,
            text           TEXT NOT NULL,
            attribution    TEXT NOT NULL,
            confidence     REAL NOT NULL,
            ai_likelihood  REAL NOT NULL,
            llm_score      REAL,
            stylo_score    REAL,
            cliche_score   REAL,
            label          TEXT NOT NULL,
            status         TEXT NOT NULL,
            created_at     TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS audit_log (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp      TEXT NOT NULL,
            event_type     TEXT NOT NULL,
            content_id     TEXT NOT NULL,
            creator_id     TEXT,
            attribution    TEXT,
            confidence     REAL,
            ai_likelihood  REAL,
            llm_score      REAL,
            stylo_score    REAL,
            cliche_score   REAL,
            status         TEXT,
            details        TEXT
        );
        """
    )
    conn.commit()
    conn.close()


def save_content(record):
    conn = _connect()
    conn.execute(
        """
        INSERT INTO content (content_id, creator_id, text, attribution, confidence,
                             ai_likelihood, llm_score, stylo_score, cliche_score,
                             label, status, created_at)
        VALUES (:content_id, :creator_id, :text, :attribution, :confidence,
                :ai_likelihood, :llm_score, :stylo_score, :cliche_score,
                :label, :status, :created_at)
        """,
        record,
    )
    conn.commit()
    conn.close()


def get_content(content_id):
    conn = _connect()
    row = conn.execute(
        "SELECT * FROM content WHERE content_id = ?", (content_id,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def update_status(content_id, status):
    conn = _connect()
    cur = conn.execute(
        "UPDATE content SET status = ? WHERE content_id = ?", (status, content_id)
    )
    conn.commit()
    changed = cur.rowcount
    conn.close()
    return changed > 0


def add_audit_entry(entry):
    """entry: dict. `details` may be a dict; it is JSON-encoded here."""
    entry = dict(entry)
    if isinstance(entry.get("details"), (dict, list)):
        entry["details"] = json.dumps(entry["details"])
    entry.setdefault("timestamp", now_iso())
    for key in ("creator_id", "attribution", "confidence", "ai_likelihood",
                "llm_score", "stylo_score", "cliche_score", "status", "details"):
        entry.setdefault(key, None)
    conn = _connect()
    conn.execute(
        """
        INSERT INTO audit_log (timestamp, event_type, content_id, creator_id,
                               attribution, confidence, ai_likelihood, llm_score,
                               stylo_score, cliche_score, status, details)
        VALUES (:timestamp, :event_type, :content_id, :creator_id, :attribution,
                :confidence, :ai_likelihood, :llm_score, :stylo_score,
                :cliche_score, :status, :details)
        """,
        entry,
    )
    conn.commit()
    conn.close()


def get_log(limit=50):
    conn = _connect()
    rows = conn.execute(
        "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    entries = []
    for row in rows:
        entry = dict(row)
        if entry.get("details"):
            try:
                entry["details"] = json.loads(entry["details"])
            except (ValueError, TypeError):
                pass
        entries.append(entry)
    return entries
