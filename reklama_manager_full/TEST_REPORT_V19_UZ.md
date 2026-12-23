# v19 tekshiruv hisoboti

## Tekshiruv natijalari — 2026-12-05
- `bash scripts_validate.sh`: **183 test muvaffaqiyatli**, 7 ta brauzer testi standart rejimda ixtiyoriy deb o‘tkazib yuboriladi.
- `RUN_BROWSER_SMOKE=1 python -m unittest tests.test_frontend_runtime tests.test_login_qr_browser -v`: **7/7 brauzer testi muvaffaqiyatli** (Chromium/Playwright).
- `tests/test_v19_policy_1000.py`: **1,000/1,000 noyob policy kirish kombinatsiyasi** production `auto_subscribe_policy()` funksiyasidan o‘tkaziladi va mustaqil kutilgan natija bilan taqqoslanadi.
- Python testlari, ichki JavaScript sintaksisi, Web App/API release kontraktlari va mobil UI tuzilma tekshiruvlari muvaffaqiyatli.

## Nimalar tekshirildi
- Yangi foydalanuvchida Auto-obuna standart `ON`; foydalanuvchining oldindan ongli `OFF` tanlovi saqlanadi.
- Auto `ON` va userbot sessiyasi ulangan bo‘lsa, qayta qo‘shilish oqimi Telethon `JoinChannelRequest` chaqiradi.
- Bot API a’zolikni tasdiqlamaguncha kampaniya hisoblagichi oshmaydi.
- Auto `OFF` holatida userbot qo‘shilish so‘rovini yubormaydi.
- FloodWait’da Auto `ON` qoladi va qayta urinish vaqti yoziladi.
- Start gate xabari Auto holatini ko‘rsatadi; Auto tugmasi bosilganda gate xabaridagi obuna/tekshirish tugmalari yangilanadi.
- Premium kartalaridagi sarlavha va izohlar, buyurtma narxi va shakl elementlari mobil ko‘rinishda alohida bloklarga ajratilgan.

## 1,000 holat haqida
`reports/V19_AUTO_SUB_POLICY_1000_CASES.csv` faylida 1,000 ta takrorlanmaydigan qaror kirish kombinatsiyasi bor. Har bir qator testda CSV sifatida o‘qilib qolmaydi: uning qiymatlari production `auto_subscribe_policy()` funksiyasiga uzatiladi. Kutilgan natija esa testdagi mustaqil qaror jadvali bilan solishtiriladi. Bu 1,000 ta alohida `if` sharti yoki 1,000 ta jonli Telegram ssenariysi degani emas; bitta umumiy runtime qoidasi 1,000 xil kirish kombinatsiyasida regressiya tekshiruvidan o‘tadi.

## Haqiqiy Telegram sinovi chegarasi
Telethon klienti va Bot API javoblari avtomatlashtirilgan testlarda mock qilingan. Test runtime kodining `JoinChannelRequest` chaqirishi va Bot API tasdig‘ini kutishini tekshiradi, ammo haqiqiy Telegram serveriga ulanmaydi. Jonli tekshiruv uchun haqiqiy bot tokeni, `API_ID`/`API_HASH`, faol Telethon sessiyasi va nazorat qilinadigan test guruhi zarur. Telegram `FloodWait` cheklovi chetlab o‘tilmaydi.
