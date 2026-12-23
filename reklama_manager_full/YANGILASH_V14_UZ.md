# v14 yangilash qo‘llanmasi

1. Serverni to‘xtat.
2. Loyiha papkasining zaxira nusxasini ol: `.env`, SQLite DB va `-wal/-shm`, `data/`, media hamda sessiyalar.
3. v14 arxivini loyiha fayllari ustiga och.
4. Eski `.env` faylni saqla; `.env.example`ni ustidan ko‘chirma.
5. `APP_MASTER_KEY`ni o‘zgartirma. DB yoki Telethon sessiyalarini o‘chirma.
6. Virtual environment faolligida `pip install -r requirements.txt` bajar.
7. `bash scripts_validate.sh` bilan lokal testlarni ishga tushir.
8. `bash start.sh` bilan serverni ishga tushir.
9. Web App → DM → diagnostika bo‘limida userbot listener holati `Ready` ekanini tekshir.
10. Alohida test kontaktdan bitta private DM yuborib, aynan userbot akkaunt javob berganini tasdiqla.

DB migratsiyasi yangi DM quota, group outbox va lease ustunlarini qo‘shadi. Mavjud akkauntlar va shifrlangan sessiyalarni o‘chirmaydi. Agar migratsiya vaqtida xato ko‘rinsa, eski DB nusxasini tiklashdan oldin logni saqla; yangi master key yaratma.

## v14 dagi DM o‘zgarishlari

- Private va group reply doimiy outbox navbatida ishlaydi.
- Telegram FloodWait/SlowMode to‘liq saqlanadi.
- Aniq yuborilmagan failure/cancel quota’ni qaytaradi.
- Noaniq send `unknown` bo‘lib qoladi va dublikatdan saqlanish uchun retry qilinmaydi.
- Kunlik quota va statistikalar `personal_timezone` bo‘yicha hisoblanadi.
- Unexpected worker exception nazoratli qayta ishga tushadi.
- Oldingi schedule, greeting, custom rules, default fallback, delay, reply-to, per-chat pause/operator, tariff va group reply saqlangan.

## Rollback

Agar v14 bilan start bo‘lmasa, avval yangi logni saqla. Kodni oldingi releasega qaytarish mumkin, ammo v14 migratsiyasi qo‘shgan ustunlarni qo‘lda o‘chirma. Rollbackdan oldin olingan DB backupni tiklash kerak bo‘lsa, `.env` va `APP_MASTER_KEY`ni ham aynan eski holatda saqlash lozim.
