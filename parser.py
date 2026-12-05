from __future__ import annotations

import re
from dataclasses import dataclass

from models import TransactionItem, TxType

# angka + suffix opsional: "25rb", "1,5jt", "25.000", "25000", "25k", "Rp 25.000"
AMOUNT_RE = re.compile(
    r"(?:(?:rp|idr)\.?\s*)?(?<![\w.,])(\d+(?:[.,]\d+)*)\s*(rb|ribu|k|jt|juta)?(?!\w)",
    re.I,
)

MULTIPLIER = {
    "rb": 1_000,
    "ribu": 1_000,
    "k": 1_000,
    "jt": 1_000_000,
    "juta": 1_000_000,
}

EXPENSE_KEYWORDS = {
    "makanan": ["makan", "minum", "kopi", "bakso", "nasi", "ayam", "snack", "jajan", "resto", "cafe", "warteg", "sarapan", "lunch", "dinner", "teh", "boba", "mie"],
    "transport": ["grab", "gojek", "ojek", "bensin", "pertalite", "pertamax", "parkir", "tol", "kereta", "krl", "mrt", "bus", "transjakarta", "angkot", "taksi", "maxim"],
    "tagihan": ["listrik", "pln", "air", "pdam", "wifi", "internet", "pulsa", "kuota", "kos", "kost", "sewa", "cicilan", "pajak", "bpjs"],
    "belanja": ["belanja", "shopee", "tokped", "tokopedia", "lazada", "blibli", "indomaret", "alfamart", "baju", "sepatu", "sabun", "skincare"],
    "hiburan": ["nonton", "bioskop", "game", "netflix", "spotify", "steam", "youtube", "karaoke", "konser"],
    "kesehatan": ["obat", "dokter", "apotek", "vitamin", "klinik", "rs", "puskesmas"],
}

INCOME_CATEGORY_KEYWORDS = {
    "gaji": ["gaji", "gajian", "payroll"],
    "bonus": ["bonus", "thr", "insentif", "tunjangan"],
    "freelance": ["freelance", "proyek", "project", "klien", "client", "jasa"],
    "penjualan": ["jual", "jualan", "omzet", "laku"],
    "investasi": ["dividen", "bunga", "profit", "cuan", "saham", "reksadana"],
    "transfer": ["refund", "cashback", "reimburse", "reimbursement"],
}

INCOME_HINT_WORDS = {
    "gaji", "gajian", "payroll", "bonus", "thr", "insentif", "tunjangan",
    "pemasukan", "income", "masuk", "terima", "diterima", "dapat", "dapet",
    "refund", "cashback", "reimburse", "reimbursement", "omzet", "dividen",
    "komisi", "freelance", "cuan", "profit",
}

INCOME_TAGS = {"pemasukan", "income", "masuk", "gaji", "bonus", "freelance", "investasi"}


@dataclass
class Expense:
    amount: int
    category: str
    note: str


def _to_int(number: str, suffix: str | None) -> int:
    if suffix:
        # Tangani "1.500rb" (ribuan pakai titik + suffix) vs "1,5jt" (desimal + suffix)
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", number):
            base = float(number.replace(".", ""))
        elif re.fullmatch(r"\d{1,3}(?:,\d{3})+", number):
            base = float(number.replace(",", ""))
        else:
            base = float(number.replace(",", "."))
        return int(round(base * MULTIPLIER[suffix.lower()]))
    # Tanpa suffix: titik/koma dianggap pemisah ribuan ("25.000", "1.500.000")
    return int(re.sub(r"[.,]", "", number))


def _detect_tx_type(text: str, tag: str | None) -> TxType:
    stripped = text.strip()
    if stripped.startswith("+"):
        return "income"
    if tag and tag.lower() in INCOME_TAGS:
        return "income"

    lower = stripped.lower()
    if "transfer masuk" in lower or "uang masuk" in lower or "saldo masuk" in lower:
        return "income"

    words = set(re.findall(r"[a-z]+", lower))
    if words & INCOME_HINT_WORDS:
        return "income"
    return "expense"


def _guess_category(text: str, tx_type: TxType, tag: str | None) -> str:
    if tag:
        clean_tag = tag.lower()
        if clean_tag not in {"pemasukan", "income", "pengeluaran", "expense"}:
            return clean_tag

    words = set(re.findall(r"[a-z]+", text.lower()))
    if tx_type == "income":
        for category, keywords in INCOME_CATEGORY_KEYWORDS.items():
            if words & set(keywords):
                return category
        return "pemasukan"

    for category, keywords in EXPENSE_KEYWORDS.items():
        if words & set(keywords):
            return category
    return "lainnya"


def parse_single_line(text: str) -> TransactionItem | None:
    stripped = text.strip()
    if not stripped:
        return None

    matches = list(AMOUNT_RE.finditer(stripped))
    if not matches:
        return None

    # Prioritas: angka dengan suffix (rb/jt/k); kalau tidak ada, ambil angka terbesar
    with_suffix = [m for m in matches if m.group(2)]
    if with_suffix:
        chosen = with_suffix[-1]
    else:
        chosen = max(matches, key=lambda m: _to_int(m.group(1), None))

    amount = _to_int(chosen.group(1), chosen.group(2))
    if amount <= 0:
        return None

    tag_match = re.search(r"#(\w+)", stripped)
    tag = tag_match.group(1) if tag_match else None
    tx_type = _detect_tx_type(stripped, tag)

    raw_note = (stripped[: chosen.start()] + " " + stripped[chosen.end() :]).strip()
    raw_note = re.sub(r"^\+\s*", "", raw_note)
    raw_note = re.sub(r"\s+", " ", raw_note)

    category = _guess_category(raw_note or stripped, tx_type, tag)
    clean_note = re.sub(r"#\w+", "", raw_note).strip()
    # Bersihkan sisa simbol/prefix seperti "rp" di akhir/awal jika masih tersisa
    clean_note = re.sub(r"\b(?:rp|idr)\.?\b", "", clean_note, flags=re.I).strip()
    clean_note = re.sub(r"\s+", " ", clean_note) or category

    return TransactionItem(
        amount=amount,
        category=category,
        note=clean_note,
        tx_type=tx_type,
        source="regex",
    )


def parse_transactions_regex(text: str) -> list[TransactionItem]:
    """Parse 1 atau banyak transaksi dari teks (dipisah baris baru atau titik koma)."""
    parts = [p.strip() for p in re.split(r"[\n;]+", text) if p.strip()]
    results: list[TransactionItem] = []
    for part in parts:
        item = parse_single_line(part)
        if item:
            results.append(item)
    return results


def parse_expense(text: str) -> Expense | None:
    """Helper kompatibilitas untuk 1 item pengeluaran/transaksi."""
    item = parse_single_line(text)
    if not item:
        return None
    return Expense(amount=item.amount, category=item.category, note=item.note)


if __name__ == "__main__":
    samples = [
        "makan siang 25rb",
        "25.000 kopi",
        "bensin 50k #transport",
        "kos 1,5jt",
        "beli 2 kopi 50rb",
        "+gaji 7,5jt",
        "dapat cashback tokped 15rb",
        "nasi padang 28rb\nparkir 3rb",
    ]
    for sample in samples:
        print(sample, "->", parse_transactions_regex(sample))
