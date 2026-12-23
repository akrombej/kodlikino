# Reklama Manager v15.2 — tekshiruv hisoboti

## Lokal natijalar

- `python -m pytest -q`: **87 passed, 8 subtests passed**.
- `python -m compileall -q app tests`: PASS.
- `app/static/index.html` va `app/static/connect.html` ichidagi inline JavaScript sintaksisi (`node --check`): PASS.
- ZIP tuzilmasi: faqat `reklama_manager_full/` ildiz papkasi bor; Termux’dagi avvalgi `unzip -d /storage/emulated/0/yanami` buyrug‘i fayllarni kerakli loyiha ichiga joylaydi: PASS.
- `.env`, SQLite DB, `data/`, media va Telethon session arxivda yo‘qligi tekshirildi: PASS.

## Test qamrovi

- Telegram login, resend/2FA UI shartnomalari va session/migratsiya tekshiruvlari.
- Guruhlar to‘plami va xabarlar to‘plami DB oqimlari.
- Obunachi kampaniyasi, a’zolik darvozasi va membership hodisalari.
- Reklama rejalarining API/UI shartnomalari.
- DM userbot, kalit-so‘z, standart fallback, ish jadvali, timezone, 200 greeting, outbox, kvota, FloodWait va dublikatdan himoya.
- Bildirishnoma markazi va frontend bootstrap/dinamik modal klik regressiyasi.

## Jonli sinov chegarasi

Bu natijalar lokal testlar va mock Telegram/API muhitidan olingan. Haqiqiy Telegram akkauntiga login qilish, haqiqiy guruhga xabar yuborish va real DM yetkazilishi ushbu muhitda bajarilmadi. Ishga tushirgach, alohida test akkaunt bilan Telegram live-sinovi zarur.
