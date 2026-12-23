# Reklama Manager v15.8 — test hisoboti

- `bash scripts_validate.sh`: PASS.
- Python compileall: PASS.
- Python unit/integration suite: **134/134 PASS**.
- Inline JavaScript (`node --check`): PASS.
- Playwright/Chromium connect-page smoke: PASS; AQSh raqami E.164 formatiga o‘tishi, login start/resend so‘rovlari va transport uzilganda foydalanuvchiga aniq xabar ko‘rsatilishi tekshirildi.
- Login API route va Telethon timeout/cleanup contract testlari: PASS.
- Oldingi kampaniya, DM, migratsiya, tarif va Web App testlari ham qayta ishga tushirildi.

## Chegaralar

Haqiqiy Telegram akkauntida OTP yuborish va Android Telegram WebView + Cloudflare tunnel orqali live sinov bu muhitda bajarilmadi. Browser testlari Playwright/Chromium'da mock transport bilan bajarildi. Haqiqiy tarmoqdagi uzilishda Uvicorn logidagi `MTProto login start received/completed/failed` yozuvlari so‘rov qayergacha yetganini aniqlash uchun qo‘shildi.
