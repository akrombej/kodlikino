# Reklama Manager v15.7 — sinov hisoboti

## Tekshiruv natijasi

- `python -m compileall -q app tests`: PASS.
- `python -m unittest discover -s tests -v`: **130/130 PASS**.
- `bash scripts_validate.sh`: PASS.
- Inline JavaScript sintaksisi (`node --check`): PASS.
- Web App tuzilma/navigatsiya contract guard: PASS.
- Playwright/Chromium browser smoke: PASS. Mock API orqali account-connect bosilishi, `/api/connect-ticket` POST so‘rovi va `/connect#ticket` same-origin navigatsiya manzili tekshirildi.
- Campaign lifecycle testlari: to‘lgan buyurtmani tanlamaslik, prompt history, oxirgi joy race'i, eski taklif tugmalarini olib tashlash, 90 kunlik fixed deadline, leaver va replacement hisoblari: PASS.
- Master-key format testlari: mavjud 64 belgili hex va URL-safe Base64 formatlari: PASS.
- Additive DB migration: PASS; eski kampaniya/a’zo ma’lumotlari o‘chirilmaydi.

## Jonli muhitda tekshirilmagan

- Haqiqiy Telegram OTP/SMS/App code, 2FA va sessiyani serverda saqlash — foydalanuvchining TG_API_ID/TG_API_HASH hamda Telegram akkaunti bilan live sinov talab qiladi.
- Haqiqiy Telegram Bot API `chat_member` update oqimi va 24/7 uzoq muddatli kuzatuv — serverni ishga tushirgandan keyin tasdiqlanishi kerak.
- Browser smoke test Telegram Android WebView yoki Cloudflare domenidagi real navigatsiya emas; u API va navigatsiya manzilini mock muhitda tekshiradi.

## Muhim chegaralar

- Ommaviy Telegram guruhidagi tashqi yoki avvaldan ko‘chirilgan havolalarni bot to‘liq bekor qila olmaydi. v15.7 bilan yuborilgan bot xabarlarining tugmalari maqsad to‘lganda olib tashlanadi; oldingi versiyalarda message ID saqlanmagan xabarlarni orqaga topib tahrirlashning Bot API yo‘li yo‘q.
- Maqsad allaqachon to‘liq bo‘lsa, kech/organik qo‘shilish paid targetni oshirmaydi. Haqiqiy bo‘sh joy ochilganda yangi a’zolik replacement sifatida hisoblanishi mumkin.
- `.env`, `APP_MASTER_KEY`, SQLite baza, `data/`, media va Telegram sessiyalari release ZIP'ga kiritilmagan.
