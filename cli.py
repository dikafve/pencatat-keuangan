from __future__ import annotations

import asyncio
import mimetypes
import shlex
import uuid
from pathlib import Path

import bot
import db
from config import get_settings


async def run_cli() -> None:
    settings = get_settings()
    db.init_db(settings.db_path)
    wa_id = next(iter(settings.allowed_numbers), "6281234567890")

    print("=== Simulator Bot Keuangan WA ===")
    print(f"DB      : {settings.db_path}")
    print(f"User ID : {wa_id}")
    print(f"AI Mode : {'AKTIF (' + settings.gemini_model + ')' if settings.ai_enabled else 'NONAKTIF (pakai regex fallback; isi GEMINI_API_KEY di .env untuk AI & OCR)'}")
    print("Ketik pesan seperti di WA (mis. 'makan siang 25rb', 'rekap', 'riwayat').")
    print("Untuk tes foto struk: /foto path/ke/struk.jpg [caption opsional]")
    print("Ketik 'exit' atau 'quit' untuk keluar.\n")

    while True:
        try:
            line = input("Kamu > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nSampai jumpa!")
            break

        if not line:
            continue
        if line.lower() in {"exit", "quit", "/exit", "/quit"}:
            print("Sampai jumpa!")
            break

        msg_id = f"cli-{uuid.uuid4().hex[:12]}"

        if line.startswith("/foto "):
            try:
                parts = shlex.split(line[6:].strip())
            except ValueError as exc:
                print(f"Bot  > Format path salah: {exc}\n")
                continue

            if not parts:
                print("Bot  > Pakai: /foto path/ke/struk.jpg [caption]\n")
                continue

            img_path = Path(parts[0]).expanduser()
            caption = " ".join(parts[1:])
            if not img_path.is_file():
                print(f"Bot  > File tidak ditemukan: {img_path}\n")
                continue

            mime_type, _ = mimetypes.guess_type(str(img_path))
            reply = await bot.handle_image_message(
                wa_id=wa_id,
                msg_id=msg_id,
                image_bytes=img_path.read_bytes(),
                mime_type=mime_type or "image/jpeg",
                caption=caption,
                settings=settings,
            )
            print(f"Bot  > {reply}\n")
            continue

        reply = await bot.handle_text_message(
            wa_id=wa_id,
            msg_id=msg_id,
            text=line,
            settings=settings,
        )
        if reply:
            print(f"Bot  > {reply}\n")


if __name__ == "__main__":
    asyncio.run(run_cli())
