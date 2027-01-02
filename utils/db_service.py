import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "query_link_v2.db"


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS business_verifications (
                company_key TEXT PRIMARY KEY,
                business_name TEXT NOT NULL,
                owner_email TEXT NOT NULL,
                reg_type TEXT NOT NULL,
                reg_number TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Pending',
                note TEXT DEFAULT '',
                updated_at TEXT NOT NULL
            )
            """
        )


def get_verification(business_name: str, owner_email: str):
    init_db()
    key = f"{business_name.strip().lower()}::{owner_email.strip().lower()}"
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM business_verifications WHERE company_key = ?",
            (key,),
        ).fetchone()
        return dict(row) if row else None


def save_verification(
    business_name: str,
    owner_email: str,
    reg_type: str,
    reg_number: str,
    status: str,
    note: str = "",
):
    init_db()
    key = f"{business_name.strip().lower()}::{owner_email.strip().lower()}"
    now = datetime.utcnow().isoformat()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO business_verifications
                (company_key, business_name, owner_email, reg_type, reg_number, status, note, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(company_key) DO UPDATE SET
                business_name = excluded.business_name,
                owner_email = excluded.owner_email,
                reg_type = excluded.reg_type,
                reg_number = excluded.reg_number,
                status = excluded.status,
                note = excluded.note,
                updated_at = excluded.updated_at
            """,
            (
                key,
                business_name.strip(),
                owner_email.strip().lower(),
                reg_type,
                reg_number.strip(),
                status,
                note,
                now,
            ),
        )
    return get_verification(business_name, owner_email)