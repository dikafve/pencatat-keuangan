from __future__ import annotations

import logging
from typing import Any, Literal

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from models import TransactionItem

log = logging.getLogger("wa-expense.ai")

TEXT_SYSTEM_PROMPT = """
Kamu adalah asisten pencatat keuangan pribadi berbahasa Indonesia.
Tugasmu mengekstrak transaksi keuangan dari pesan chat WhatsApp pengguna.

Aturan ketat:
1. Jika pesan bukan catatan transaksi keuangan (misalnya sapaan, pertanyaan umum, ucapan terima kasih, atau tidak ada nominal uang yang jelas), set `is_financial = false` dan `items = []`.
2. Satu pesan bisa berisi satu atau beberapa transaksi (misalnya: "beli bakso 20rb sama es teh 5rb" -> 2 item).
3. `tx_type` hanya boleh `"expense"` (pengeluaran) atau `"income"` (pemasukan seperti gaji, bonus, transfer masuk, refund, cashback, hasil jualan, bayaran klien).
4. `amount` harus bilangan bulat positif dalam Rupiah (IDR). Contoh: "25rb" -> 25000, "1,5jt" -> 1500000, "50k" -> 50000. Jangan jadikan jumlah barang (misalnya "2 kopi 50rb" -> amount 50000) sebagai nominal.
5. `category` satu kata huruf kecil yang rapi.
   - Pengeluaran: makanan, transport, tagihan, belanja, hiburan, kesehatan, pendidikan, lainnya.
   - Pemasukan: gaji, bonus, freelance, penjualan, investasi, transfer, lainnya.
   - Jika user menulis hashtag eksplisit (misal `#kopi` atau `#liburan`), gunakan nama hashtag tanpa `#` sebagai `category`.
6. `note` adalah deskripsi singkat yang jelas dalam bahasa Indonesia (tanpa nominal dan tanpa hashtag).
""".strip()

RECEIPT_SYSTEM_PROMPT = """
Kamu adalah asisten pencatat keuangan pribadi yang membaca foto struk/nota/bukti transfer.
Tugasmu mengekstrak transaksi keuangan dari gambar struk atau bukti bayar.

Aturan ketat:
1. Jika gambar BUKAN struk, nota, invoice, atau bukti transfer (atau angka totalnya tidak terbaca sama sekali), set `is_financial = false`, `items = []`, dan jelaskan singkat di `reason`.
2. Secara default, catat **1 transaksi total akhir** yang benar-benar dibayar pada struk (Grand Total / Total Bayar), dengan `note` berisi nama toko/merchant + ringkasan singkat belanjaan (misal: "Indomaret (roti, susu, air mineral)").
3. HANYA pecah menjadi beberapa item jika caption dari user secara eksplisit meminta dipisah per item (misal: "pisah", "rinci", "per item").
4. Untuk bukti transfer masuk / mutasi kredit yang jelas uang masuk (atau jika caption menyatakan uang masuk), set `tx_type = "income"`; selain itu set `tx_type = "expense"`.
5. `amount` wajib bilangan bulat positif dalam Rupiah (IDR).
6. `category` satu kata huruf kecil (makanan, transport, tagihan, belanja, hiburan, kesehatan, transfer, gaji, lainnya). Jika caption punya `#hashtag`, pakai hashtag itu.
""".strip()


class AIParsedItem(BaseModel):
    tx_type: Literal["expense", "income"] = Field(description="Jenis transaksi: expense atau income.")
    amount: int = Field(description="Nominal transaksi dalam Rupiah (bilangan bulat > 0).")
    category: str = Field(description="Kategori singkat huruf kecil, misal makanan, transport, gaji.")
    note: str = Field(description="Catatan singkat transaksi.")


class AIParsedResponse(BaseModel):
    is_financial: bool = Field(description="True jika input berisi transaksi keuangan valid.")
    items: list[AIParsedItem] = Field(default_factory=list, description="Daftar transaksi yang diekstrak.")
    reason: str = Field(default="", description="Alasan singkat jika bukan transaksi atau gambar tidak terbaca.")


class AIParseOutcome(BaseModel):
    """Hasil terstruktur dari Gemini (membedakan non-finansial vs gagal API)."""

    is_financial: bool
    items: list[TransactionItem]
    reason: str = ""


def _normalize_items(raw_items: list[AIParsedItem], source: str) -> list[TransactionItem]:
    normalized: list[TransactionItem] = []
    for item in raw_items:
        if item.amount <= 0:
            continue
        cat = (item.category or "lainnya").strip().lower().lstrip("#")
        cat = cat.split()[0] if cat else "lainnya"
        note = (item.note or cat).strip()
        normalized.append(
            TransactionItem(
                amount=int(item.amount),
                category=cat,
                note=note,
                tx_type=item.tx_type,
                source=source,
            )
        )
    return normalized


def _build_client(api_key: str) -> genai.Client:
    return genai.Client(api_key=api_key)


def _extract_parsed(response: Any) -> AIParsedResponse | None:
    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, AIParsedResponse):
        return parsed
    if isinstance(parsed, dict):
        return AIParsedResponse.model_validate(parsed)
    text = getattr(response, "text", None)
    if text:
        return AIParsedResponse.model_validate_json(text)
    return None


def parse_text_with_gemini(
    text: str,
    api_key: str,
    model: str = "gemini-2.5-flash",
    client: Any = None,
) -> AIParseOutcome | None:
    """Parse chat bebas memakai Gemini. Return None jika API key kosong atau request gagal."""
    if not api_key and client is None:
        return None

    try:
        genai_client = client or _build_client(api_key)
        response = genai_client.models.generate_content(
            model=model,
            contents=f"Pesan user: {text}",
            config=types.GenerateContentConfig(
                system_instruction=TEXT_SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_schema=AIParsedResponse,
                temperature=0.1,
            ),
        )
        parsed = _extract_parsed(response)
        if parsed is None:
            return None

        items = _normalize_items(parsed.items, source="gemini")
        return AIParseOutcome(
            is_financial=bool(parsed.is_financial and items),
            items=items,
            reason=parsed.reason,
        )
    except Exception as exc:
        log.warning("Gemini text parsing gagal, fallback ke regex: %s", exc)
        return None


def parse_receipt_with_gemini(
    image_bytes: bytes,
    mime_type: str,
    caption: str,
    api_key: str,
    model: str = "gemini-2.5-flash",
    client: Any = None,
) -> AIParseOutcome | None:
    """Baca foto struk/bukti bayar memakai Gemini multimodal. Return None jika gagal."""
    if not api_key and client is None:
        return None

    prompt = "Ekstrak transaksi dari foto struk / bukti pembayaran ini."
    if caption.strip():
        prompt += f"\nCaption dari user: {caption.strip()}"

    try:
        genai_client = client or _build_client(api_key)
        response = genai_client.models.generate_content(
            model=model,
            contents=[
                prompt,
                types.Part.from_bytes(data=image_bytes, mime_type=mime_type or "image/jpeg"),
            ],
            config=types.GenerateContentConfig(
                system_instruction=RECEIPT_SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_schema=AIParsedResponse,
                temperature=0.1,
            ),
        )
        parsed = _extract_parsed(response)
        if parsed is None:
            return None

        items = _normalize_items(parsed.items, source="gemini-ocr")
        return AIParseOutcome(
            is_financial=bool(parsed.is_financial and items),
            items=items,
            reason=parsed.reason,
        )
    except Exception as exc:
        log.warning("Gemini receipt OCR gagal: %s", exc)
        return None
