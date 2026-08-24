"""SQLite persistence for leads.

One table, no ORM. The schema is small enough that raw SQL stays readable and
the repo stays dependency-light.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    company       TEXT NOT NULL,
    email         TEXT,
    industry      TEXT,
    company_size  TEXT,
    current_tool  TEXT,
    monthly_spend INTEGER DEFAULT 0,
    timeline      TEXT,
    source        TEXT,
    notes         TEXT,
    score         INTEGER,
    band          TEXT,
    reasoning     TEXT,
    signals       TEXT DEFAULT '[]',
    next_action   TEXT,
    scored_by     TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_leads_score ON leads(score DESC);
"""

LEAD_FIELDS = (
    "name",
    "company",
    "email",
    "industry",
    "company_size",
    "current_tool",
    "monthly_spend",
    "timeline",
    "source",
    "notes",
)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        path = Path(current_app.config["DATABASE"])
        path.parent.mkdir(parents=True, exist_ok=True)
        g.db = sqlite3.connect(path, detect_types=sqlite3.PARSE_DECLTYPES)
        g.db.row_factory = sqlite3.Row
    return g.db


def close_db(exc=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db() -> None:
    get_db().executescript(SCHEMA)
    get_db().commit()


def init_app(app) -> None:
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()


def _row_to_lead(row: sqlite3.Row) -> dict:
    lead = dict(row)
    try:
        lead["signals"] = json.loads(lead.get("signals") or "[]")
    except json.JSONDecodeError:
        lead["signals"] = []
    return lead


def list_leads(band: str | None = None, query: str | None = None) -> list[dict]:
    """Return leads in call order: highest score first, newest as tiebreak."""
    sql = "SELECT * FROM leads"
    clauses: list[str] = []
    params: list = []

    if band in ("hot", "warm", "cold"):
        clauses.append("band = ?")
        params.append(band)
    if query:
        clauses.append("(name LIKE ? OR company LIKE ? OR notes LIKE ?)")
        like = f"%{query}%"
        params.extend([like, like, like])
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY COALESCE(score, -1) DESC, created_at DESC"

    return [_row_to_lead(r) for r in get_db().execute(sql, params).fetchall()]


def get_lead(lead_id: int) -> dict | None:
    row = get_db().execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
    return _row_to_lead(row) if row else None


def create_lead(data: dict) -> int:
    db = get_db()
    timestamp = now()
    cur = db.execute(
        """INSERT INTO leads
           (name, company, email, industry, company_size, current_tool,
            monthly_spend, timeline, source, notes, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            data.get("name", "").strip(),
            data.get("company", "").strip(),
            data.get("email", "").strip(),
            data.get("industry", "").strip(),
            data.get("company_size", "").strip(),
            data.get("current_tool", "").strip(),
            int(data.get("monthly_spend") or 0),
            data.get("timeline", "").strip(),
            data.get("source", "").strip(),
            data.get("notes", "").strip(),
            timestamp,
            timestamp,
        ),
    )
    db.commit()
    return int(cur.lastrowid)


def update_lead(lead_id: int, data: dict) -> None:
    db = get_db()
    db.execute(
        """UPDATE leads SET
             name=?, company=?, email=?, industry=?, company_size=?,
             current_tool=?, monthly_spend=?, timeline=?, source=?, notes=?,
             updated_at=?
           WHERE id=?""",
        (
            data.get("name", "").strip(),
            data.get("company", "").strip(),
            data.get("email", "").strip(),
            data.get("industry", "").strip(),
            data.get("company_size", "").strip(),
            data.get("current_tool", "").strip(),
            int(data.get("monthly_spend") or 0),
            data.get("timeline", "").strip(),
            data.get("source", "").strip(),
            data.get("notes", "").strip(),
            now(),
            lead_id,
        ),
    )
    db.commit()


def save_verdict(lead_id: int, verdict) -> None:
    db = get_db()
    db.execute(
        """UPDATE leads SET score=?, band=?, reasoning=?, signals=?,
                            next_action=?, scored_by=?, updated_at=?
           WHERE id=?""",
        (
            verdict.score,
            verdict.band,
            verdict.reasoning,
            json.dumps(verdict.signals),
            verdict.next_action,
            verdict.scored_by,
            now(),
            lead_id,
        ),
    )
    db.commit()


def delete_lead(lead_id: int) -> None:
    db = get_db()
    db.execute("DELETE FROM leads WHERE id = ?", (lead_id,))
    db.commit()


def pipeline_stats() -> dict:
    """The four dashboard numbers. Plain arithmetic over stored scores."""
    rows = get_db().execute(
        "SELECT score, band, monthly_spend FROM leads"
    ).fetchall()

    scored = [r["score"] for r in rows if r["score"] is not None]
    return {
        "total": len(rows),
        "hot": sum(1 for r in rows if r["band"] == "hot"),
        "warm": sum(1 for r in rows if r["band"] == "warm"),
        "cold": sum(1 for r in rows if r["band"] == "cold"),
        "unscored": len(rows) - len(scored),
        "avg_score": round(sum(scored) / len(scored)) if scored else 0,
        "pipeline_spend": sum(int(r["monthly_spend"] or 0) for r in rows),
        "hot_spend": sum(
            int(r["monthly_spend"] or 0) for r in rows if r["band"] == "hot"
        ),
    }
