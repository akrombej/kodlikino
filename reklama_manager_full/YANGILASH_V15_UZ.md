# V15 yangilash qo‘llanmasi

1. Amaldagi loyiha papkasidan `.env`, SQLite bazasi va `data/` katalogining zaxira nusxasini oling.
2. `APP_MASTER_KEY` ni almashtirmang. Telethon sessiyalarini o‘chirmang.
3. V15 ZIP arxivini ochib, kod fayllarini eski loyiha bilan almashtiring.
4. `pip install -r requirements.txt` buyrug‘ini ishga tushiring.
5. `bash start.sh` bilan servisni ishga tushiring.
6. DM → Shaxsiy xabarlar bo‘limida:
   - Avto javob yoqilganini;
   - Standart javob matni bo‘sh emasligini;
   - Jadvalni alohida yoqib, rejim/vaqt va ikkita javobni belgilaganingizni;
   - 200 salomlashuvni yoqib, alohida salomlashuv javobini saqlaganingizni tekshiring.
7. `Sinov javobini ko‘rish` orqali oddiy, kalit-so‘zga mos kelmaydigan xabarni sinang. U standart javobni qaytarishi kerak.
8. Ikkinchi Telegram akkauntdan haqiqiy xabar yuborib, DM tarixi va diagnostikadagi `Oxirgi sabab`/navbat holatini tekshiring.

## Migratsiya
`dm_settings.personal_greeting_reply` ustuni additive migration orqali qo‘shiladi. Eski `personal_text`, ish/dam olish javoblari, userbot akkaunt yozuvlari va Telegram sessiyalari saqlanadi. Migration SQLite jadvalini o‘chirib qayta yaratmaydi.
