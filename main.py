from __future__ import annotations

import hashlib
import hmac
import json
import logging

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse

import bot
import db
import wa_client
from config import Settings, get_settings

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("wa-expense")

app = FastAPI(title="WA Expense Tracker")
settings = get_settings()
db.init_db(settings.db_path)


def _current_settings() -> Settings:
    return getattr(app.state, "settings_override", None) or settings


async def process_incoming_text(wa_id: str, msg_id: str, text: str) -> None:
    cfg = _current_settings()
    reply = await bot.handle_text_message(wa_id, msg_id, text, cfg)
    if reply:
        await wa_client.send_text(wa_id, reply, cfg.wa_token, cfg.phone_number_id)


async def process_incoming_image(wa_id: str, msg_id: str, media_id: str, caption: str) -> None:
    cfg = _current_settings()
    try:
        image_bytes, mime_type = await wa_client.download_media(media_id, cfg.wa_token)
    except Exception as exc:
        log.error("Gagal download media WA %s: %s", media_id, exc)
        await wa_client.send_text(
            wa_id,
            "Gagal mengunduh foto dari WhatsApp. Coba kirim ulang sebentar lagi ya.",
            cfg.wa_token,
            cfg.phone_number_id,
        )
        return

    reply = await bot.handle_image_message(wa_id, msg_id, image_bytes, mime_type, caption, cfg)
    if reply:
        await wa_client.send_text(wa_id, reply, cfg.wa_token, cfg.phone_number_id)


@app.get("/webhook")
async def verify(
    mode: str = Query("", alias="hub.mode"),
    token: str = Query("", alias="hub.verify_token"),
    challenge: str = Query("", alias="hub.challenge"),
):
    """Dipanggil Meta sekali saat klik 'Verify and save' di dashboard."""
    cfg = _current_settings()
    if not cfg.verify_token:
        raise HTTPException(status_code=500, detail="VERIFY_TOKEN belum dikonfigurasi")
    if mode == "subscribe" and hmac.compare_digest(token, cfg.verify_token):
        return Response(content=challenge, media_type="text/plain")
    raise HTTPException(status_code=403, detail="verify token salah")


@app.post("/webhook")
async def receive(request: Request, background: BackgroundTasks):
    cfg = _current_settings()
    if not cfg.app_secret:
        raise HTTPException(status_code=500, detail="APP_SECRET belum dikonfigurasi")

    raw = await request.body()
    sent_sig = request.headers.get("X-Hub-Signature-256", "")
    expected = "sha256=" + hmac.new(cfg.app_secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sent_sig, expected):
        raise HTTPException(status_code=403, detail="signature tidak valid")

    payload = json.loads(raw.decode("utf-8"))
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for msg in change.get("value", {}).get("messages", []):
                wa_id = msg.get("from", "")
                if cfg.allowed_numbers and wa_id not in cfg.allowed_numbers:
                    log.warning("Pesan dari nomor tak dikenal diabaikan: %s", wa_id)
                    continue

                msg_id = msg.get("id", "")
                msg_type = msg.get("type")

                if msg_type == "text":
                    body = msg.get("text", {}).get("body", "")
                    background.add_task(process_incoming_text, wa_id, msg_id, body)
                elif msg_type == "image":
                    img = msg.get("image", {})
                    media_id = img.get("id", "")
                    caption = img.get("caption", "")
                    if media_id:
                        background.add_task(process_incoming_image, wa_id, msg_id, media_id, caption)

    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
async def root():
    cfg = _current_settings()
    ai_badge = "Aktif (" + cfg.gemini_model + ")" if cfg.ai_enabled else "Belum aktif (pakai regex fallback)"
    wa_badge = "Terkonfigurasi" if cfg.wa_configured else "Belum lengkap (isi .env)"
    return f"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>WA Pencatat Keuangan</title>
  <style>
    body {{ font-family: system-ui, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 32px; }}
    .card {{ max-width: 560px; margin: 40px auto; background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 24px; }}
    h1 {{ margin-top: 0; font-size: 1.35rem; }}
    .row {{ display: flex; justify-content: space-between; padding: 10px 0; border-bottom: 1px solid #334155; }}
    .row:last-of-type {{ border-bottom: none; }}
    code {{ background: #0f172a; padding: 2px 6px; border-radius: 6px; color: #38bdf8; }}
    a {{ color: #38bdf8; text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    p.hint {{ color: #94a3b8; font-size: 0.92rem; line-height: 1.5; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>WA Pencatat Keuangan — Server Aktif</h1>
    <div class="row"><span>Status Server</span><strong>OK</strong></div>
    <div class="row"><span>Gemini AI / OCR</span><strong>{ai_badge}</strong></div>
    <div class="row"><span>Meta WhatsApp API</span><strong>{wa_badge}</strong></div>
    <div class="row"><span>Endpoint Webhook</span><code>/webhook</code></div>
    <div class="row"><span>Health Check</span><a href="/health">/health</a></div>
    <div class="row"><span>API Docs</span><a href="/docs">/docs</a></div>
    <p class="hint">
      Ini adalah backend webhook WhatsApp. Untuk chat &amp; tes lokal di terminal, jalankan
      <code>python cli.py</code>.
    </p>
  </div>
</body>
</html>"""


@app.get("/health")
async def health():
    cfg = _current_settings()
    return {
        "ok": True,
        "ai_enabled": cfg.ai_enabled,
        "wa_configured": cfg.wa_configured,
    }
