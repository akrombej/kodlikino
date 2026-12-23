# Reklama Manager v15.6 — test hisoboti

## Natija
- `python -m compileall -q app tests`: PASS.
- `python -m unittest discover -s tests -v`: **119/119 PASS**.
- `bash scripts_validate.sh`: PASS.
- Inline JavaScript sintaksisi: PASS.
- Web App tuzilmasi/navigatsiyasi va mustaqil kampaniya oynasi: PASS.
- Chromium brauzer smoke tests: PASS (Telegram initData va API mock), jumladan alohida Premium sahifasi, Free/Premium imkoniyatlari, profil havolasi va Premium navigatsiyasi.
- DM `∞`: 7+ javob bir chatga yuborilishiga ruxsat, global kunlik tarif kvotasi esa saqlanishi test qilingan.
- DM brauzer sinovi: `∞` tanlanganda API payload `personal_daily_limit=0` va `personal_reply_mode=every_message` bo‘lishi tekshirilgan.
- Majburiy guruh: Free bloklanishi, Premium bypass, API gate, bot middleware: PASS.
- Kampaniya: 90 kunlik fixed deadline, leaver/replacement, gate-only membership, 3-guruh limiti, 100 faol buyurtma va 5x navbat, 2x retention narxi: PASS.
- DB eski sxemadan additive migratsiya: PASS.

## Test chegarasi
Telegram serveriga jonli Bot API/MTProto xabarlari, Android qurilmadagi doimiy fon ishlashi va tashqi foydalanuvchilar bilan 24/7 stress-test bu muhitda bajarilmagan. Chromium sinovi mock API bilan; Python Telegram transport sinovlari mock/fake client ishlatadi. Real ishga tushgach, botni test guruhida administrator qilib, bitta test foydalanuvchi bilan a’zolikdan chiqish/qayta kirish oqimini tekshirish kerak.

## Hisob-kitob izohi
Telegram Bot API barcha noma’lum guruh a’zolarini to‘liq ro‘yxat qilmagani sababli hisob real-time `chat_member` hodisalari va DBda kuzatilgan a’zolar/pending foydalanuvchilarning `getChatMember` qayta tekshiruvlariga tayanadi. Noma’lum organik a’zolar tarixini soxta tarzda to‘ldirmaydi.
