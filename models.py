from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

TxType = Literal["expense", "income"]


@dataclass(frozen=True)
class TransactionItem:
    """Representasi 1 transaksi keuangan hasil parsing (teks / struk)."""

    amount: int
    category: str
    note: str
    tx_type: TxType = "expense"
    source: str = "regex"
