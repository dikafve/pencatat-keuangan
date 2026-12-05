import hashlib
import hmac
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

import bot
import db
import main
from ai_parser import AIParsedItem, AIParsedResponse
from config import Settings


def _make_settings(tmp_path, gemini_key="", allowed=None) -> Settings:
    db_file = str(tmp_path / "bot.db")
    db.init_db(db_file)
    return Settings(
        verify_token="verify-123",
        app_secret="secret-xyz",
        wa_token="wa-token",
        phone_number_id="123456",
        allowed_numbers=allowed or set(),
        gemini_api_key=gemini_key,
        gemini_model="gemini-2.5-flash",
        db_path=db_file,
        tz_name="Asia/Jakarta",
    )


@pytest.mark.asyncio
async def test_bot_commands_and_fallback_flow(tmp_path):
    cfg = _make_settings(tmp_path)
    wa_id = "628123"

    r_help = await bot.handle_text_message(wa_id, "m1", "help", cfg)
    assert "Cara Pakai Bot Keuangan" in r_help

    r_in = await bot.handle_text_message(wa_id, "m2", "+gaji 5jt", cfg)
    assert "💰" in r_in and "Rp5.000.000" in r_in

    r_out = await bot.handle_text_message(wa_id, "m3", "makan siang 25rb\nparkir 3rb", cfg)
    assert "Tersimpan 2 transaksi" in r_out

    r_recap = await bot.handle_text_message(wa_id, "m4", "rekap", cfg)
    assert "Pemasukan : +Rp5.000.000" in r_recap
    assert "Pengeluaran: -Rp28.000" in r_recap
    assert "Selisih    : Rp4.972.000" in r_recap

    r_day = await bot.handle_text_message(wa_id, "m5", "rekap hari", cfg)
    assert "Rekap Hari Ini" in r_day

    r_week = await bot.handle_text_message(wa_id, "m6", "rekap minggu", cfg)
    assert "Rekap Minggu Ini" in r_week

    r_hist = await bot.handle_text_message(wa_id, "m7", "riwayat 5", cfg)
    assert "3 Transaksi Terakhir" in r_hist

    # Hapus spesifik ID #2 (makan siang)
    r_del_id = await bot.handle_text_message(wa_id, "m8", "hapus 2", cfg)
    assert "Dihapus [#2]" in r_del_id

    # Hapus terakhir (#3 parkir)
    r_undo = await bot.handle_text_message(wa_id, "m9", "hapus", cfg)
    assert "Dihapus [#3]" in r_undo


@pytest.mark.asyncio
async def test_bot_image_message_requires_ai_or_parses(tmp_path):
    cfg_no_ai = _make_settings(tmp_path, gemini_key="")
    reply_no_ai = await bot.handle_image_message("6281", "img1", b"abc", "image/jpeg", "", cfg_no_ai)
    assert "GEMINI_API_KEY" in reply_no_ai

    fake_client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **_: SimpleNamespace(
                parsed=AIParsedResponse(
                    is_financial=True,
                    items=[AIParsedItem(tx_type="expense", amount=45000, category="makanan", note="Kopi Kenangan")],
                ),
                text=None,
            )
        )
    )
    cfg_ai = _make_settings(tmp_path, gemini_key="fake-key")
    reply_ok = await bot.handle_image_message("6281", "img2", b"abc", "image/jpeg", "", cfg_ai, ai_client=fake_client)
    assert "📸" in reply_ok and "Rp45.000" in reply_ok and "Kopi Kenangan" in reply_ok


def test_webhook_verification_and_dispatch(tmp_path, monkeypatch):
    cfg = _make_settings(tmp_path, allowed={"628111"})
    main.app.state.settings_override = cfg

    sent_messages = []

    async def fake_send_text(to, body, wa_token, phone_number_id, http_client=None):
        sent_messages.append((to, body))
        return True

    monkeypatch.setattr(main.wa_client, "send_text", fake_send_text)
    monkeypatch.setattr(
        main.wa_client,
        "download_media",
        AsyncMock(return_value=(b"fake-img", "image/jpeg")),
    )

    client = TestClient(main.app)

    # Root & Health
    root_resp = client.get("/")
    assert root_resp.status_code == 200 and "WA Pencatat Keuangan" in root_resp.text

    h = client.get("/health")
    assert h.status_code == 200 and h.json()["ok"] is True

    # GET verify valid & invalid
    ok_verify = client.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "verify-123", "hub.challenge": "999"})
    assert ok_verify.status_code == 200 and ok_verify.text == "999"

    bad_verify = client.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "salah", "hub.challenge": "999"})
    assert bad_verify.status_code == 403

    # POST payload
    payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {"id": "wamid.1", "from": "628111", "type": "text", "text": {"body": "kopi 18rb"}},
                                {"id": "wamid.2", "from": "628999", "type": "text", "text": {"body": "kopi 99rb"}},
                            ]
                        }
                    }
                ]
            }
        ]
    }
    raw = json.dumps(payload).encode("utf-8")
    sig = "sha256=" + hmac.new(cfg.app_secret.encode(), raw, hashlib.sha256).hexdigest()

    bad_sig_resp = client.post("/webhook", content=raw, headers={"X-Hub-Signature-256": "sha256=deadbeef"})
    assert bad_sig_resp.status_code == 403

    ok_resp = client.post("/webhook", content=raw, headers={"X-Hub-Signature-256": sig})
    assert ok_resp.status_code == 200
    assert len(sent_messages) == 1
    assert sent_messages[0][0] == "628111"
    assert "Rp18.000" in sent_messages[0][1]

    main.app.state.settings_override = None
