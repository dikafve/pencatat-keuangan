from __future__ import annotations

import asyncio
import calendar
import re
from datetime import datetime, timedelta
from typing import Any

import db
from ai_parser import parse_receipt_with_gemini, parse_text_with_gemini
from config import Settings
from models import TransactionItem
from parser import parse_transactions_regex

HELP_TEXT = (
    "📒 *Cara Pakai Bot Keuangan*\n\n"
    "*Catat otomatis (teks bebas / ketik cepat):*\n"
    "• `makan siang 25rb`\n"
    "• `bensin 50k #transport`\n"
    "• `tadi beli kopi 22rb sama roti 15rb`\n"
    "• `+gaji 7,5jt` atau `dapet transfer freelance 500rb`\n"
    "• Kirim *foto struk / bukti transfer* (bisa tambah caption misal `#belanja` atau `pisah`)\n\n"
    "*Perintah:*\n"
    "• `rekap` → ringkasan bulan ini\n"
    "• `rekap hari` → hari ini\n"
    "• `rekap minggu` → minggu ini (Senin–Minggu)\n"
    "• `rekap lalu` → bulan lalu\n"
    "• `riwayat` / `riwayat 15` → daftar transaksi terakhir\n"
    "• `hapus` → hapus catatan terakhir\n"
    "• `hapus <id>` → hapus catatan tertentu (lihat ID di `riwayat`)"
)


def rupiah(n: int) -> str:
    sign = "-" if n < 0 else ""
    return f"{sign}Rp{abs(n):,}".replace(",", ".")


def _format_saved_reply(saved_rows: list[dict]) -> str:
    if len(saved_rows) == 1:
        r = saved_rows[0]
        icon = "💰" if r["tx_type"] == "income" else "✅"
        sign = "+" if r["tx_type"] == "income" else "-"
        return f"{icon} [#{r['id']}] {r['note']} — {sign}{rupiah(r['amount'])} [{r['category']}]"

    lines = [f"✅ Tersimpan {len(saved_rows)} transaksi:"]
    total_in = 0
    total_out = 0
    for r in saved_rows:
        if r["tx_type"] == "income":
            total_in += r["amount"]
            lines.append(f"• [#{r['id']}] +{rupiah(r['amount'])} — {r['note']} [{r['category']}]")
        else:
            total_out += r["amount"]
            lines.append(f"• [#{r['id']}] -{rupiah(r['amount'])} — {r['note']} [{r['category']}]")
    if total_in:
        lines.append(f"Total masuk: +{rupiah(total_in)}")
    if total_out:
        lines.append(f"Total keluar: -{rupiah(total_out)}")
    return "\n".join(lines)


def _date_range_for_period(period: str, now: datetime) -> tuple[str, str, str]:
    today = now.date()
    if period == "day":
        d = today.isoformat()
        return d, d, f"Hari Ini ({today.strftime('%d/%m/%Y')})"
    if period == "week":
        start = today - timedelta(days=today.weekday())
        end = start + timedelta(days=6)
        return start.isoformat(), end.isoformat(), f"Minggu Ini ({start.strftime('%d/%m')}–{end.strftime('%d/%m/%Y')})"
    if period == "last_month":
        year, month = today.year, today.month - 1
        if month == 0:
            year, month = year - 1, 12
        last_day = calendar.monthrange(year, month)[1]
        return f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{last_day:02d}", f"Bulan {month:02d}/{year}"

    # default: current month
    year, month = today.year, today.month
    last_day = calendar.monthrange(year, month)[1]
    return f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{last_day:02d}", f"Bulan {month:02d}/{year}"


def build_recap(wa_id: str, period: str, settings: Settings) -> str:
    now = datetime.now(settings.tz)
    start_date, end_date, label = _date_range_for_period(period, now)
    summary = db.period_summary(wa_id, start_date, end_date, db_path=settings.db_path)

    if not summary["income_rows"] and not summary["expense_rows"]:
        return f"Belum ada transaksi tercatat untuk {label}."

    lines = [
        f"📊 *Rekap {label}*",
        f"Pemasukan : +{rupiah(summary['income_total'])}",
        f"Pengeluaran: -{rupiah(summary['expense_total'])}",
        f"Selisih    : {rupiah(summary['net'])}",
    ]

    if summary["expense_rows"]:
        lines.append("")
        lines.append("*Pengeluaran per kategori:*")
        for cat, amount, n in summary["expense_rows"]:
            lines.append(f"• {cat}: {rupiah(amount)} ({n}x)")

    if summary["income_rows"]:
        lines.append("")
        lines.append("*Pemasukan per kategori:*")
        for cat, amount, n in summary["income_rows"]:
            lines.append(f"• {cat}: +{rupiah(amount)} ({n}x)")

    return "\n".join(lines)


def build_history(wa_id: str, limit: int, settings: Settings) -> str:
    rows = db.recent_transactions(wa_id, limit=limit, db_path=settings.db_path)
    if not rows:
        return "Belum ada transaksi tercatat."

    lines = [f"🧾 *{len(rows)} Transaksi Terakhir:*"]
    for r in rows:
        tgl = r["created_at"][5:10].replace("-", "/")  # MM/DD
        sign = "+" if r["tx_type"] == "income" else "-"
        lines.append(f"• [#{r['id']}] {tgl} | {sign}{rupiah(r['amount'])} | {r['note']} [{r['category']}]")
    lines.append("\nKetik `hapus <id>` untuk hapus item tertentu.")
    return "\n".join(lines)


async def _parse_text_items(text: str, settings: Settings, ai_client: Any = None) -> tuple[list[TransactionItem], str | None]:
    """Parse pesan teks: coba Gemini AI dulu jika aktif, fallback ke regex jika AI tidak tersedia/error."""
    if settings.ai_enabled or ai_client is not None:
        outcome = await asyncio.to_thread(
            parse_text_with_gemini,
            text,
            settings.gemini_api_key,
            settings.gemini_model,
            ai_client,
        )
        if outcome is not None:
            if outcome.is_financial and outcome.items:
                return outcome.items, None
            # AI yakin ini bukan transaksi keuangan
            return [], outcome.reason or None

    return parse_transactions_regex(text), None


async def handle_text_message(
    wa_id: str,
    msg_id: str,
    text: str,
    settings: Settings,
    ai_client: Any = None,
) -> str | None:
    """Proses pesan teks dan return teks balasan (None jika pesan duplikat)."""
    cmd = text.strip().lower()

    if cmd in {"help", "bantuan", "?", "menu", "start", "/start"}:
        return HELP_TEXT

    if cmd in {"rekap", "rekap ini", "rekap bulan", "rekap bulan ini"}:
        return build_recap(wa_id, "month", settings)
    if cmd in {"rekap hari", "rekap hari ini", "hari ini"}:
        return build_recap(wa_id, "day", settings)
    if cmd in {"rekap minggu", "rekap minggu ini", "minggu ini"}:
        return build_recap(wa_id, "week", settings)
    if cmd in {"rekap lalu", "rekap bulan lalu", "bulan lalu"}:
        return build_recap(wa_id, "last_month", settings)

    hist_match = re.fullmatch(r"(?:riwayat|history|list)(?:\s+(\d+))?", cmd)
    if hist_match:
        limit = int(hist_match.group(1) or 10)
        limit = max(1, min(limit, 30))
        return build_history(wa_id, limit, settings)

    if cmd in {"hapus", "undo"}:
        row = db.delete_last(wa_id, db_path=settings.db_path)
        if not row:
            return "Belum ada catatan untuk dihapus."
        sign = "+" if row["tx_type"] == "income" else "-"
        return f"🗑️ Dihapus [#{row['id']}]: {row['note']} ({sign}{rupiah(row['amount'])})"

    del_id_match = re.fullmatch(r"hapus\s+#?(\d+)", cmd)
    if del_id_match:
        tx_id = int(del_id_match.group(1))
        row = db.delete_by_id(wa_id, tx_id, db_path=settings.db_path)
        if not row:
            return f"Catatan #{tx_id} tidak ditemukan."
        sign = "+" if row["tx_type"] == "income" else "-"
        return f"🗑️ Dihapus [#{row['id']}]: {row['note']} ({sign}{rupiah(row['amount'])})"

    items, reason = await _parse_text_items(text, settings, ai_client=ai_client)
    if not items:
        hint = f"{reason}\n\n" if reason else "Nominalnya belum kebaca atau bukan catatan transaksi 😅\n\n"
        return hint + HELP_TEXT

    now_iso = datetime.now(settings.tz).isoformat(timespec="seconds")
    saved = db.add_transactions(wa_id, msg_id, items, now_iso, db_path=settings.db_path)
    if not saved:
        return None
    return _format_saved_reply(saved)


async def handle_image_message(
    wa_id: str,
    msg_id: str,
    image_bytes: bytes,
    mime_type: str,
    caption: str,
    settings: Settings,
    ai_client: Any = None,
) -> str | None:
    """Proses foto struk/bukti bayar via Gemini multimodal OCR."""
    if not settings.ai_enabled and ai_client is None:
        return "Fitur baca foto struk butuh `GEMINI_API_KEY` di file `.env`. Untuk sekarang, kirim catatan pakai teks dulu ya."

    outcome = await asyncio.to_thread(
        parse_receipt_with_gemini,
        image_bytes,
        mime_type,
        caption,
        settings.gemini_api_key,
        settings.gemini_model,
        ai_client,
    )
    if outcome is None:
        return "Maaf, sistem AI lagi gangguan saat membaca foto struk. Coba kirim ulang atau ketik manual ya."

    if not outcome.is_financial or not outcome.items:
        detail = outcome.reason or "Foto tidak terbaca sebagai struk atau bukti transaksi."
        return f"Struk belum bisa dicatat: {detail}"

    now_iso = datetime.now(settings.tz).isoformat(timespec="seconds")
    saved = db.add_transactions(wa_id, msg_id, outcome.items, now_iso, db_path=settings.db_path)
    if not saved:
        return None
    return "📸 " + _format_saved_reply(saved)
