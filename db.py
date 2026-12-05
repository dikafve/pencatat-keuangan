from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from typing import Iterable

from models import TransactionItem


def _resolve_db_path(db_path: str | None) -> str:
    return db_path or os.getenv("DB_PATH", "expenses.db")


@contextmanager
def conn(db_path: str | None = None):
    c = sqlite3.connect(_resolve_db_path(db_path))
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def init_db(db_path: str | None = None) -> None:
    """Inisialisasi tabel dan migrasi ringan agar kompatibel dengan DB versi lama."""
    with conn(db_path) as c:
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                wa_id TEXT NOT NULL,
                msg_id TEXT UNIQUE,
                tx_type TEXT NOT NULL DEFAULT 'expense',
                amount INTEGER NOT NULL,
                category TEXT NOT NULL,
                note TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )

        # Migrasi untuk database lama yang belum punya kolom tx_type
        cols = {row["name"] for row in c.execute("PRAGMA table_info(expenses)").fetchall()}
        if "tx_type" not in cols:
            c.execute("ALTER TABLE expenses ADD COLUMN tx_type TEXT NOT NULL DEFAULT 'expense'")

        c.execute(
            """
            CREATE TABLE IF NOT EXISTS processed_messages (
                msg_id TEXT PRIMARY KEY,
                wa_id TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        c.execute("CREATE INDEX IF NOT EXISTS idx_wa_month ON expenses (wa_id, created_at)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_wa_type_date ON expenses (wa_id, tx_type, created_at)")


def add_transactions(
    wa_id: str,
    msg_id: str,
    items: Iterable[TransactionItem],
    created_at: str,
    db_path: str | None = None,
) -> list[dict]:
    """Simpan 1 atau beberapa transaksi dari 1 pesan WA secara idempotent.

    Return list dict transaksi yang berhasil disimpan; list kosong jika msg_id sudah pernah diproses.
    """
    items_list = list(items)
    if not items_list:
        return []

    with conn(db_path) as c:
        # Cek idempotency pada tabel processed_messages dan kolom msg_id lama
        already_processed = c.execute(
            "SELECT 1 FROM processed_messages WHERE msg_id = ?",
            (msg_id,),
        ).fetchone()
        if already_processed:
            return []

        legacy_dup = c.execute(
            "SELECT 1 FROM expenses WHERE msg_id = ? OR msg_id = ?",
            (msg_id, f"{msg_id}:0"),
        ).fetchone()
        if legacy_dup:
            return []

        c.execute(
            "INSERT INTO processed_messages (msg_id, wa_id, created_at) VALUES (?, ?, ?)",
            (msg_id, wa_id, created_at),
        )

        inserted: list[dict] = []
        for idx, item in enumerate(items_list):
            row_msg_id = msg_id if idx == 0 else f"{msg_id}:{idx}"
            cur = c.execute(
                """
                INSERT INTO expenses (wa_id, msg_id, tx_type, amount, category, note, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (wa_id, row_msg_id, item.tx_type, item.amount, item.category, item.note, created_at),
            )
            inserted.append(
                {
                    "id": cur.lastrowid,
                    "wa_id": wa_id,
                    "tx_type": item.tx_type,
                    "amount": item.amount,
                    "category": item.category,
                    "note": item.note,
                    "created_at": created_at,
                }
            )
        return inserted


def add_expense(
    wa_id: str,
    msg_id: str,
    amount: int,
    category: str,
    note: str,
    created_at: str,
    tx_type: str = "expense",
    db_path: str | None = None,
) -> bool:
    """Helper kompatibilitas untuk menyimpan 1 transaksi."""
    saved = add_transactions(
        wa_id=wa_id,
        msg_id=msg_id,
        items=[TransactionItem(amount=amount, category=category, note=note, tx_type=tx_type)],  # type: ignore[arg-type]
        created_at=created_at,
        db_path=db_path,
    )
    return len(saved) > 0


def period_summary(
    wa_id: str,
    start_date: str,
    end_date: str,
    db_path: str | None = None,
) -> dict:
    """Rekap pemasukan & pengeluaran pada rentang tanggal inklusif (YYYY-MM-DD)."""
    with conn(db_path) as c:
        rows = c.execute(
            """
            SELECT tx_type, category, SUM(amount) AS total, COUNT(*) AS n
            FROM expenses
            WHERE wa_id = ?
              AND substr(created_at, 1, 10) >= ?
              AND substr(created_at, 1, 10) <= ?
            GROUP BY tx_type, category
            ORDER BY total DESC
            """,
            (wa_id, start_date, end_date),
        ).fetchall()

    income_rows = [(r["category"], r["total"], r["n"]) for r in rows if r["tx_type"] == "income"]
    expense_rows = [(r["category"], r["total"], r["n"]) for r in rows if r["tx_type"] != "income"]

    income_total = sum(total for _, total, _ in income_rows)
    expense_total = sum(total for _, total, _ in expense_rows)

    return {
        "income_total": income_total,
        "expense_total": expense_total,
        "net": income_total - expense_total,
        "income_rows": income_rows,
        "expense_rows": expense_rows,
    }


def monthly_summary(wa_id: str, year: int, month: int, db_path: str | None = None):
    """Helper kompatibilitas rekap pengeluaran bulanan."""
    prefix = f"{year:04d}-{month:02d}"
    summary = period_summary(wa_id, f"{prefix}-01", f"{prefix}-31", db_path=db_path)
    return summary["expense_total"], summary["expense_rows"]


def recent_transactions(wa_id: str, limit: int = 10, db_path: str | None = None) -> list[dict]:
    """Ambil N transaksi terbaru milik user."""
    with conn(db_path) as c:
        rows = c.execute(
            """
            SELECT id, tx_type, amount, category, note, created_at
            FROM expenses
            WHERE wa_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (wa_id, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def delete_last(wa_id: str, db_path: str | None = None) -> dict | None:
    """Hapus pencatatan terakhir, return datanya (atau None kalau kosong)."""
    with conn(db_path) as c:
        row = c.execute(
            "SELECT id, tx_type, amount, category, note, created_at FROM expenses WHERE wa_id = ? ORDER BY id DESC LIMIT 1",
            (wa_id,),
        ).fetchone()
        if not row:
            return None
        c.execute("DELETE FROM expenses WHERE id = ?", (row["id"],))
        return dict(row)


def delete_by_id(wa_id: str, tx_id: int, db_path: str | None = None) -> dict | None:
    """Hapus pencatatan tertentu berdasarkan ID (hanya milik wa_id bersangkutan)."""
    with conn(db_path) as c:
        row = c.execute(
            "SELECT id, tx_type, amount, category, note, created_at FROM expenses WHERE wa_id = ? AND id = ?",
            (wa_id, tx_id),
        ).fetchone()
        if not row:
            return None
        c.execute("DELETE FROM expenses WHERE id = ? AND wa_id = ?", (tx_id, wa_id))
        return dict(row)
