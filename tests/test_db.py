import sqlite3

import db
from models import TransactionItem


def test_legacy_db_migration(tmp_path):
    db_file = str(tmp_path / "legacy.db")
    conn = sqlite3.connect(db_file)
    conn.execute(
        """
        CREATE TABLE expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            wa_id TEXT NOT NULL,
            msg_id TEXT UNIQUE,
            amount INTEGER NOT NULL,
            category TEXT NOT NULL,
            note TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "INSERT INTO expenses (wa_id, msg_id, amount, category, note, created_at) VALUES (?,?,?,?,?,?)",
        ("628111", "old-msg-1", 25000, "makanan", "bakso", "2026-12-01T12:00:00+07:00"),
    )
    conn.commit()
    conn.close()

    db.init_db(db_file)

    # Duplicate legacy msg_id harus ditolak
    dup = db.add_transactions(
        "628111",
        "old-msg-1",
        [TransactionItem(amount=25000, category="makanan", note="bakso")],
        "2026-12-01T12:00:00+07:00",
        db_path=db_file,
    )
    assert dup == []

    summary = db.period_summary("628111", "2026-12-01", "2026-12-31", db_path=db_file)
    assert summary["expense_total"] == 25000
    assert summary["income_total"] == 0


def test_add_multi_items_idempotency_and_summary(tmp_path):
    db_file = str(tmp_path / "test.db")
    db.init_db(db_file)

    items = [
        TransactionItem(amount=20_000, category="makanan", note="bakso", tx_type="expense"),
        TransactionItem(amount=5_000, category="makanan", note="es teh", tx_type="expense"),
        TransactionItem(amount=1_000_000, category="freelance", note="desain logo", tx_type="income"),
    ]
    saved = db.add_transactions("6281", "msg-100", items, "2026-12-05T10:00:00+07:00", db_path=db_file)
    assert len(saved) == 3

    # Retry webhook dengan msg_id sama harus diabaikan
    retry = db.add_transactions("6281", "msg-100", items, "2026-12-05T10:00:00+07:00", db_path=db_file)
    assert retry == []

    summary = db.period_summary("6281", "2026-12-01", "2026-12-31", db_path=db_file)
    assert summary["income_total"] == 1_000_000
    assert summary["expense_total"] == 25_000
    assert summary["net"] == 975_000
    assert summary["expense_rows"] == [("makanan", 25_000, 2)]
    assert summary["income_rows"] == [("freelance", 1_000_000, 1)]


def test_recent_and_delete_isolation(tmp_path):
    db_file = str(tmp_path / "test.db")
    db.init_db(db_file)

    db.add_expense("userA", "m1", 10_000, "makanan", "kopi", "2026-12-05T09:00:00+07:00", db_path=db_file)
    db.add_expense("userA", "m2", 30_000, "transport", "ojek", "2026-12-05T09:05:00+07:00", db_path=db_file)
    db.add_expense("userB", "m3", 50_000, "belanja", "sabun", "2026-12-05T09:10:00+07:00", db_path=db_file)

    recent_a = db.recent_transactions("userA", limit=5, db_path=db_file)
    assert len(recent_a) == 2
    assert recent_a[0]["note"] == "ojek"

    # userB tidak boleh menghapus transaksi milik userA
    first_a_id = recent_a[1]["id"]
    assert db.delete_by_id("userB", first_a_id, db_path=db_file) is None

    deleted = db.delete_by_id("userA", first_a_id, db_path=db_file)
    assert deleted is not None and deleted["note"] == "kopi"

    last_a = db.delete_last("userA", db_path=db_file)
    assert last_a is not None and last_a["note"] == "ojek"
    assert db.delete_last("userA", db_path=db_file) is None
