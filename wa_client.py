from __future__ import annotations

import logging

import httpx

log = logging.getLogger("wa-expense.wa")

GRAPH_API_VERSION = "v23.0"


async def send_text(
    to: str,
    body: str,
    wa_token: str,
    phone_number_id: str,
    http_client: httpx.AsyncClient | None = None,
) -> bool:
    """Kirim pesan teks balasan via Meta WhatsApp Cloud API."""
    if not wa_token or not phone_number_id:
        log.error("WA_TOKEN atau PHONE_NUMBER_ID belum dikonfigurasi.")
        return False

    url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{phone_number_id}/messages"
    headers = {"Authorization": f"Bearer {wa_token}"}
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {"body": body},
    }

    if http_client is not None:
        r = await http_client.post(url, headers=headers, json=payload)
        if r.status_code >= 400:
            log.error("Gagal kirim balasan WA: %s %s", r.status_code, r.text)
            return False
        return True

    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(url, headers=headers, json=payload)
        if r.status_code >= 400:
            log.error("Gagal kirim balasan WA: %s %s", r.status_code, r.text)
            return False
        return True


async def download_media(
    media_id: str,
    wa_token: str,
    http_client: httpx.AsyncClient | None = None,
) -> tuple[bytes, str]:
    """Ambil URL media dari Meta Graph API lalu download binary-nya."""
    if not wa_token:
        raise RuntimeError("WA_TOKEN belum dikonfigurasi.")

    meta_url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{media_id}"
    headers = {"Authorization": f"Bearer {wa_token}"}

    async def _fetch(client: httpx.AsyncClient) -> tuple[bytes, str]:
        meta_resp = await client.get(meta_url, headers=headers)
        meta_resp.raise_for_status()
        meta_json = meta_resp.json()
        media_url = meta_json["url"]
        mime_type = meta_json.get("mime_type", "image/jpeg")

        file_resp = await client.get(media_url, headers=headers)
        file_resp.raise_for_status()
        return file_resp.content, mime_type

    if http_client is not None:
        return await _fetch(http_client)

    async with httpx.AsyncClient(timeout=20) as client:
        return await _fetch(client)
