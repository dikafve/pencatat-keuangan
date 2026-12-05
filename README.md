# WA Pencatat Keuangan

Bot WhatsApp pencatat pemasukan & pengeluaran pribadi (FastAPI + Meta WhatsApp Cloud API + SQLite + Gemini AI).

## Fitur Utama
- **Catat Pengeluaran & Pemasukan**: ketik cepat (`makan siang 25rb`, `+gaji 7,5jt`) atau bahasa bebas via Gemini AI (`tadi beli nasi uduk 15rb sama es teh 5rb, terus dapet transfer klien 500rb`).
- **Baca Foto Struk / Bukti Transfer (OCR)**: kirim foto struk langsung di WhatsApp (atau lewat simulator CLI `/foto`), otomatis diekstrak oleh Gemini multimodal.
- **Fallback Otomatis**: jika `GEMINI_API_KEY` belum diisi atau API lagi gangguan, otomatis pakai regex parser lokal.
- **Rekap Lengkap**: `rekap` (bulan ini), `rekap hari`, `rekap minggu`, `rekap lalu`, `riwayat`, `hapus`, dan `hapus <id>`.
- **Simulator CLI Lokal**: tes semua fitur langsung dari terminal tanpa perlu konek ke Meta dulu.

## Jalanin Lokal (Windows PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env   # isi token / GEMINI_API_KEY
pytest                        # jalankan unit test
python cli.py                 # simulator chat lokal (termasuk /foto struk.jpg)
uvicorn main:app --reload --port 8000
```

## Expose ke Internet (Development)
```bash
ngrok http 8000
```
Ambil URL HTTPS-nya, mis. `https://abcd.ngrok-free.app`.

## Setup di Meta WhatsApp Cloud API
1. Buka `developers.facebook.com` > **Create App** > tipe **Business** > tambah produk **WhatsApp**.
2. **WhatsApp > API Setup**: catat **Phone number ID**, tambahkan nomor WA lu di field "To" (verifikasi kode).
3. **App settings > Basic**: salin **App secret** ke `.env` (`APP_SECRET`).
4. **WhatsApp > Configuration > Webhook**:
   - Callback URL: `https://abcd.ngrok-free.app/webhook`
   - Verify token: sama dengan `VERIFY_TOKEN` di `.env`
   - Klik **Verify and save**, lalu subscribe ke field **messages**.
5. **Token permanen**: **Business Settings > Users > System Users** > buat user, kasih akses ke app + WABA (permission `whatsapp_business_messaging` dan `whatsapp_business_management`), generate token, taruh di `WA_TOKEN`.

## Setup Gemini API (AI Parsing & Foto Struk)
1. Buka Google AI Studio (`aistudio.google.com/apikey`) lalu buat API key.
2. Masukkan ke `.env` sebagai `GEMINI_API_KEY=...`.
3. Tanpa `GEMINI_API_KEY`, bot tetap jalan untuk pesan teks memakai regex parser (`parser.py`).

## Contoh Pemakaian
- `makan siang 25rb`
- `bensin 50k #transport`
- `kos 1,5jt`
- `+gaji 7,5jt`
- `dapet cashback tokped 15rb`
- `rekap` / `rekap hari` / `rekap minggu` / `rekap lalu`
- `riwayat` / `riwayat 15`
- `hapus` / `hapus 12` / `help`
