import hashlib
import hmac
import logging
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request, Response

load_dotenv()

import db  # noqa: E402  (setelah load_dotenv supaya DB_PATH kebaca)
from parser import parse_expense  # noqa: E402

VERIFY_TOKEN = os.environ["VERIFY_TOKEN"]          # string bebas, nanti diisi sama di dashboard Meta
APP_SECRET = os.environ["APP_SECRET"]              # Meta app > Settings > Basic > App secret
WA_TOKEN = os.environ["WA_TOKEN"]                  # access token (pakai System User token biar nggak kedaluwarsa)
PHONE_NUMBER_ID = os.environ["PHONE_NUMBER_ID"]    # ID nomor bisnis/test dari API Setup
ALLOWED_NUMBERS = {n.strip() for n in os.getenv("ALLOWED_NUMBERS", "").split(",") if n.strip()}
GRAPH_URL = f"https://graph.facebook.com/v23.0/{PHONE_NUMBER_ID}/messages"
TZ = ZoneInfo("Asia/Jakarta")

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("wa-expense")

app = FastAPI(title="WA Expense Tracker")
db.init_db()

HELP_TEXT = (
    "Cara pakai:\n"
    "• makan siang 25rb\n"
    "• bensin 50k #transport\n"
    "• kos 1,5jt\n\n"
    "Perintah:\n"
    "• rekap → pengeluaran bulan ini\n"
    "• rekap lalu → bulan lalu\n"
    "• hapus → hapus catatan terakhir"
)


def rupiah(n: int) -> str:
    return "Rp" + f"{n:,}".replace(",", ".")


async def send_text(to: str, body: str) -> None:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(
            GRAPH_URL,
            headers={"Authorization": f"Bearer {WA_TOKEN}"},
            json={"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": body}},
        )
        if r.status_code >= 400:
            log.error("Gagal kirim balasan: %s %s", r.status_code, r.text)


def build_recap(wa_id: str, last_month: bool) -> str:
    now = datetime.now(TZ)
    year, month = now.year, now.month
    if last_month:
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    total, rows = db.monthly_summary(wa_id, year, month)
    label = f"{month:02d}/{year}"
    if not rows:
        return f"Belum ada pengeluaran tercatat untuk {label}."
    lines = [f"Rekap {label}", f"Total: {rupiah(total)}", ""]
    lines += [f"• {cat}: {rupiah(amount)} ({n}x)" for cat, amount, n in rows]
    return "\n".join(lines)


async def handle_text(wa_id: str, msg_id: str, text: str) -> None:
    cmd = text.strip().lower()

    if cmd in {"help", "bantuan", "?", "menu"}:
        return await send_text(wa_id, HELP_TEXT)
    if cmd in {"rekap", "rekap ini"}:
        return await send_text(wa_id, build_recap(wa_id, last_month=False))
    if cmd in {"rekap lalu", "rekap bulan lalu"}:
        return await send_text(wa_id, build_recap(wa_id, last_month=True))
    if cmd in {"hapus", "undo"}:
        row = db.delete_last(wa_id)
        msg = f"Dihapus: {row['note']} ({rupiah(row['amount'])})" if row else "Belum ada catatan untuk dihapus."
        return await send_text(wa_id, msg)

    expense = parse_expense(text)
    if not expense:
        return await send_text(wa_id, "Nominalnya nggak kebaca 😅\n\n" + HELP_TEXT)

    saved = db.add_expense(
        wa_id, msg_id, expense.amount, expense.category, expense.note,
        datetime.now(TZ).isoformat(timespec="seconds"),
    )
    if saved:  # kalau False berarti webhook retry, jangan balas dobel
        await send_text(wa_id, f"✅ {expense.note} — {rupiah(expense.amount)} [{expense.category}]")


# --- Webhook ---------------------------------------------------------------

@app.get("/webhook")
async def verify(
    mode: str = Query("", alias="hub.mode"),
    token: str = Query("", alias="hub.verify_token"),
    challenge: str = Query("", alias="hub.challenge"),
):
    """Dipanggil Meta sekali saat lu klik 'Verify and save' di dashboard."""
    if mode == "subscribe" and hmac.compare_digest(token, VERIFY_TOKEN):
        return Response(content=challenge, media_type="text/plain")
    raise HTTPException(status_code=403, detail="verify token salah")


@app.post("/webhook")
async def receive(request: Request, background: BackgroundTasks):
    raw = await request.body()

    # pastikan request benar-benar dari Meta
    sent_sig = request.headers.get("X-Hub-Signature-256", "")
    expected = "sha256=" + hmac.new(APP_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sent_sig, expected):
        raise HTTPException(status_code=403, detail="signature tidak valid")

    payload = await request.json()
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for msg in change.get("value", {}).get("messages", []):
                if msg.get("type") != "text":
                    continue
                wa_id = msg["from"]
                if ALLOWED_NUMBERS and wa_id not in ALLOWED_NUMBERS:
                    log.warning("Pesan dari nomor tak dikenal diabaikan: %s", wa_id)
                    continue
                background.add_task(handle_text, wa_id, msg["id"], msg["text"]["body"])

    return {"status": "ok"}  # balas cepat, Meta bakal retry kalau lama


@app.get("/health")
async def health():
    return {"ok": True}
