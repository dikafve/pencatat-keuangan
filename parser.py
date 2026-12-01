import re
from dataclasses import dataclass

# angka + suffix opsional: "25rb", "1,5jt", "25.000", "25000", "25k"
AMOUNT_RE = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)*)\s*(rb|ribu|k|jt|juta)?(?!\w)", re.I)

MULTIPLIER = {"rb": 1_000, "ribu": 1_000, "k": 1_000, "jt": 1_000_000, "juta": 1_000_000}

# kata kunci -> kategori (tambah sendiri sesuai kebutuhan)
CATEGORY_KEYWORDS = {
    "makanan": ["makan", "minum", "kopi", "bakso", "nasi", "ayam", "snack", "jajan", "resto", "cafe", "warteg"],
    "transport": ["grab", "gojek", "ojek", "bensin", "parkir", "tol", "kereta", "bus", "angkot", "taksi"],
    "tagihan": ["listrik", "air", "wifi", "internet", "pulsa", "kuota", "kos", "sewa", "cicilan"],
    "belanja": ["belanja", "shopee", "tokped", "tokopedia", "indomaret", "alfamart", "baju", "sepatu"],
    "hiburan": ["nonton", "bioskop", "game", "netflix", "spotify", "steam"],
    "kesehatan": ["obat", "dokter", "apotek", "vitamin", "klinik"],
}


@dataclass
class Expense:
    amount: int
    category: str
    note: str


def _to_int(number: str, suffix: str | None) -> int:
    if suffix:
        # "1,5jt" -> 1.5 * 1_000_000
        return int(round(float(number.replace(",", ".")) * MULTIPLIER[suffix.lower()]))
    # tanpa suffix: titik/koma = pemisah ribuan ("25.000", "1.500.000")
    return int(re.sub(r"[.,]", "", number))


def _guess_category(text: str) -> str:
    tag = re.search(r"#(\w+)", text)
    if tag:
        return tag.group(1).lower()
    words = set(re.findall(r"[a-z]+", text.lower()))
    for category, keywords in CATEGORY_KEYWORDS.items():
        if words & set(keywords):
            return category
    return "lainnya"


def parse_expense(text: str) -> Expense | None:
    matches = list(AMOUNT_RE.finditer(text))
    if not matches:
        return None

    # prioritas: angka yang pakai suffix (rb/jt/k); kalau nggak ada, ambil angka terbesar
    with_suffix = [m for m in matches if m.group(2)]
    if with_suffix:
        chosen = with_suffix[-1]
    else:
        chosen = max(matches, key=lambda m: _to_int(m.group(1), None))

    amount = _to_int(chosen.group(1), chosen.group(2))
    if amount <= 0:
        return None

    note = (text[: chosen.start()] + " " + text[chosen.end():]).strip()
    note = re.sub(r"\s+", " ", note)
    category = _guess_category(note)
    note = re.sub(r"#\w+", "", note).strip() or category
    return Expense(amount=amount, category=category, note=note)


if __name__ == "__main__":
    for sample in ["makan siang 25rb", "25.000 kopi", "bensin 50k #transport", "kos 1,5jt", "beli 2 kopi 50rb"]:
        print(sample, "->", parse_expense(sample))
