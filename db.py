import os
import sqlite3
from contextlib import contextmanager

DB_PATH = os.getenv("DB_PATH", "expenses.db")


@contextmanager
def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init_db() -> None:
    with conn() as c:
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                wa_id TEXT NOT NULL,
                msg_id TEXT UNIQUE,          -- id pesan WA, buat cegah dobel (Meta bisa retry webhook)
                amount INTEGER NOT NULL,     -- dalam rupiah
                category TEXT NOT NULL,
                note TEXT NOT NULL,
                created_at TEXT NOT NULL     -- ISO 8601, zona WIB
            )
            """
        )
        c.execute("CREATE INDEX IF NOT EXISTS idx_wa_month ON expenses (wa_id, created_at)")


def add_expense(wa_id: str, msg_id: str, amount: int, category: str, note: str, created_at: str) -> bool:
    """Return False kalau pesan ini sudah pernah diproses."""
    try:
        with conn() as c:
            c.execute(
                "INSERT INTO expenses (wa_id, msg_id, amount, category, note, created_at) VALUES (?,?,?,?,?,?)",
                (wa_id, msg_id, amount, category, note, created_at),
            )
        return True
    except sqlite3.IntegrityError:
        return False


def monthly_summary(wa_id: str, year: int, month: int):
    prefix = f"{year:04d}-{month:02d}"
    with conn() as c:
        rows = c.execute(
            """
            SELECT category, SUM(amount) AS total, COUNT(*) AS n
            FROM expenses
            WHERE wa_id = ? AND substr(created_at, 1, 7) = ?
            GROUP BY category
            ORDER BY total DESC
            """,
            (wa_id, prefix),
        ).fetchall()
    grand_total = sum(r["total"] for r in rows)
    return grand_total, [(r["category"], r["total"], r["n"]) for r in rows]


def delete_last(wa_id: str):
    """Hapus pencatatan terakhir, return datanya (atau None kalau kosong)."""
    with conn() as c:
        row = c.execute(
            "SELECT id, amount, category, note FROM expenses WHERE wa_id = ? ORDER BY id DESC LIMIT 1",
            (wa_id,),
        ).fetchone()
        if not row:
            return None
        c.execute("DELETE FROM expenses WHERE id = ?", (row["id"],))
        return dict(row)
