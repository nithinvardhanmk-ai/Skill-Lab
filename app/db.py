"""SQLite storage for triaged tickets."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(os.environ.get("TRIAGE_DB", Path(__file__).resolve().parent.parent / "data" / "triage.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    row_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_ref  TEXT NOT NULL,
    subject     TEXT NOT NULL DEFAULT '',
    body        TEXT NOT NULL,
    category    TEXT NOT NULL,
    priority    TEXT NOT NULL,
    sentiment   TEXT NOT NULL,
    team        TEXT NOT NULL,
    reply       TEXT NOT NULL,
    confidence  REAL NOT NULL,
    signals     TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);
"""


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def save(ticket_ref: str, subject: str, body: str, r) -> dict:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with connect() as c:
        cur = c.execute(
            "INSERT INTO tickets (ticket_ref, subject, body, category, priority, sentiment, team, reply, confidence, signals, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (ticket_ref, subject, body, r.category, r.priority, r.sentiment, r.team, r.reply, r.confidence, "|".join(r.signals), now),
        )
        row_id = cur.lastrowid
    return {"row_id": row_id, "ticket_ref": ticket_ref, "subject": subject, "body": body, "created_at": now, **r.model_dump()}


def _row(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["signals"] = [s for s in d["signals"].split("|") if s]
    return d


def list_tickets(category=None, priority=None, team=None, limit=500) -> list[dict]:
    where, args = [], []
    for col, val in (("category", category), ("priority", priority), ("team", team)):
        if val:
            where.append(f"{col} = ?")
            args.append(val)
    sql = "SELECT * FROM tickets" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY row_id DESC LIMIT ?"
    with connect() as c:
        return [_row(r) for r in c.execute(sql, (*args, limit))]


def stats() -> dict:
    with connect() as c:
        total = c.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
        matrix = {}
        for r in c.execute("SELECT category, priority, COUNT(*) n FROM tickets GROUP BY category, priority"):
            matrix.setdefault(r["category"], {})[r["priority"]] = r["n"]
        def counts(col):
            return {r[col]: r["n"] for r in c.execute(f"SELECT {col}, COUNT(*) n FROM tickets GROUP BY {col}")}
        return {
            "total": total,
            "by_category_priority": matrix,
            "by_category": counts("category"),
            "by_priority": counts("priority"),
            "by_team": counts("team"),
            "by_sentiment": counts("sentiment"),
        }


def clear() -> None:
    with connect() as c:
        c.execute("DELETE FROM tickets")
        c.execute("DELETE FROM sqlite_sequence WHERE name='tickets'")
