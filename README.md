# WA Expense Tracker

Chat ke nomor WhatsApp bot -> tercatat otomatis di SQLite.

## Jalanin lokal
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # isi dulu nilainya
python parser.py            # tes cepat parser
uvicorn main:app --reload --port 8000
```

## Expose ke internet (development)
```bash
ngrok http 8000
```
Ambil URL https-nya, mis. `https://abcd.ngrok-free.app`.

## Setup di Meta
1. developers.facebook.com > Create App > tipe Business > tambah produk WhatsApp.
2. WhatsApp > API Setup: catat **Phone number ID**, tambahkan nomor WA lu di field "To" (verifikasi kode).
3. App settings > Basic: salin **App secret** ke `.env`.
4. WhatsApp > Configuration > Webhook:
   - Callback URL: `https://abcd.ngrok-free.app/webhook`
   - Verify token: sama dengan `VERIFY_TOKEN` di `.env`
   - Klik Verify and save, lalu subscribe ke field **messages**.
5. Token permanen: Business Settings > Users > System Users > buat user, kasih akses ke app + WABA
   (permission `whatsapp_business_messaging` dan `whatsapp_business_management`), generate token, taruh di `WA_TOKEN`.

## Pemakaian
- `makan siang 25rb`
- `bensin 50k #transport`
- `kos 1,5jt`
- `rekap` / `rekap lalu` / `hapus` / `help`

## Catatan
- Balasan bot berupa pesan bebas, jadi hanya terkirim kalau lu yang chat duluan dalam 24 jam terakhir (otomatis terpenuhi karena lu yang nulis).
- `ALLOWED_NUMBERS` dipakai biar cuma nomor lu yang diproses.
- Mau deploy permanen: Railway/Fly.io/VPS kecil, lalu ganti Callback URL ke domain asli.
