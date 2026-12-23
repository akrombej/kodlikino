# v15.8 yangilash — Termux

1. Serverni `Ctrl+C` bilan to‘xtating.
2. ZIP'ni eski loyiha papkasi ustiga oching; `.env`, SQLite baza, `data/`, media va Telethon sessiyalari ZIP ichida yo‘q va saqlanadi.
3. `cd /storage/emulated/0/yanami/reklama_manager_full`.
4. `cat VERSION` → `15.8.0` ekanini tekshiring.
5. `python -m pip install -r requirements.txt`.
6. `bash scripts_validate.sh`.
7. `bash start.sh`.
8. Telegram'da Profil → Telegram akkaunt → Akkauntni ulash oqimini qayta oching.

## v15.8 login transport diagnostikasi

- `connect.html` login API'ga sahifaning ayni HTTPS origin'i orqali murojaat qiladi.
- Browser transport uzilsa, endi umumiy `Failed to fetch` emas, API host ko‘rsatilgan tushunarli xabar chiqadi.
- Uvicorn logida `MTProto login start received/completed/failed` yozuvlari ko‘rinadi. Logga telefonning to‘liq raqami, OTP, 2FA paroli yoki to‘liq login ticket yozilmaydi.
- Telethon DC ulanishi 20 soniya, tasdiqlash kodini so‘rash 35 soniya bilan chegaralangan. Timeout bo‘lsa client cleanup qilinadi va API 503 qaytaradi.

Bu lokal browser/mock va avtomatlashtirilgan testlar jonli Telegram DC/Android tarmoq sinovi o‘rnini bosmaydi.
