# v20.0.0 tekshiruv hisoboti

## Avtomatlashtirilgan natijalar
- `bash scripts_validate.sh`: **189 test OK**, 7 ta optional browser test skip (umumiy rejimda).
- `RUN_BROWSER_SMOKE=1 python -m unittest tests.test_frontend_runtime tests.test_login_qr_browser -v`: **7/7 browser test OK**.
- Python compileall: OK.
- Inline JavaScript syntax (`node --check`): OK.
- Launcher port tartibi: 8080 → 8090 → 8190 → 8290 ...; 100 nomzod tekshiriladi.
- `.env` yangilash sinovi: faqat `PORT` va `APP_URL` o‘zgaradi; `BOT_TOKEN`, `TG_API_ID`, `APP_MASTER_KEY`, `DATABASE_PATH` saqlanadi.
- HTTPS URL validation: valid Cloudflare quick-tunnel origin qabul qilinadi; placeholder, HTTP, localhost, private IP va path/query URL rad etiladi.

## Real qurilmada hali bajariladigan tekshiruv
Ushbu ish muhiti foydalanuvchining Termux sessiyasi va haqiqiy `cloudflared` binary’siga ulanmagan. Shuning uchun haqiqiy Cloudflare tarmoq tunneli hamda aynan foydalanuvchining Telegram bot tokeni bilan Telegram API `sendMessage` sinovi bajarilmadi. v20 launcher ishga tushganda u avval lokal `/health`, keyin Cloudflare HTTPS `/health` ni tekshiradi; ikkisi muvaffaqiyatli bo‘lmaguncha tayyor deb e’lon qilmaydi. Telegram `BUTTON_URL_INVALID` qaytarsa, bot update’i endi yiqilmaydi va tushunarli xabar qaytaradi.
