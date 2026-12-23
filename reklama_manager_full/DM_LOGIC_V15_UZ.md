# DM Auto Javob — V15 ishlash logikasi

## Asosiy qoida
Kalit-so‘z topilishi DM javobining sharti emas. Oddiy matnli xabar, kalit-so‘zga mos kelmasa ham, jadval yoki standart javob bilan yakunlanishi kerak.

## Javob tanlash ustuvorligi
1. **Foydalanuvchi yaratgan aniq kalit-so‘z qoidasi** (`contains`, `exact`, `starts_with`). Eng yuqori `priority` birinchi.
2. **Ish vaqti jadvali** — faqat `Jadval bo‘yicha javob` yoqilgan bo‘lsa. Bu rejim salomlashish xabarlarini ham o‘z ichiga olgan barcha xabarlarga tatbiq qilinadi:
   - tanlangan ish kunida va ochilish-yopilish oralig‘ida: `personal_work_reply`;
   - qolgan barcha kun/soatlarda: `personal_off_reply`.
3. **200 ta tayyor salomlashuv kalit so‘zi** — jadval o‘chiq bo‘lsa va `personal_greetings_enabled=1` bo‘lsa. Javob `personal_greeting_reply` dan olinadi.
4. **Foydalanuvchi yaratgan `all` qoidasi** — jadval/salomlashuv mos kelmaganidan keyin zaxira qoida sifatida.
5. **Standart javob** — qolgan barcha xabarlar uchun `personal_text`. Bu qiymat bo‘sh bo‘lsa, xavfsiz standart matn qo‘llanadi.

## Ish jadvali
- `every_day`: haftaning barcha kunlari jadval bo‘yicha ish kuni deb qaraladi.
- `weekdays`: Dushanba–Juma ish kuni; Shanba/Yakshanba dam olish.
- `weekends`: Shanba/Yakshanba ish kuni; Dushanba–Juma dam olish.
- Vaqtlar foydalanuvchining `personal_timezone` mintaqasida hisoblanadi.
- Masalan, 09:00–18:00 oralig‘idan oldin va keyin off-hours javobi ishlaydi.
- 22:00–06:00 kabi tun smenasi ham qo‘llanadi.
- Jadval switchi o‘chiq bo‘lsa, ish/dam olish javoblari ishlatilmaydi; standart javob barcha mos kelmagan xabarlarga yuboriladi.

## Salomlashuvlar
- 200 ta tayyor ibora `app/dm_greetings.py` ichida deterministik ro‘yxat.
- Switch o‘chiq bo‘lsa, ular maxsus qoida sifatida tekshirilmaydi.
- Switch yoqilgan va jadval o‘chiq bo‘lsa, `personal_greeting_reply` yuboriladi.
- Salomlashuv javobi DM oynasidagi alohida tahrirlash tugmasi bilan saqlanadi.

## Sinov oynasi
`/api/dm/test` endi quyidagilarni alohida qaytaradi:
- `rule_matched`: foydalanuvchi yaratgan qoida mos keldimi;
- `will_reply`: amalda javob matni tanlandimi;
- `reply_source`: qaysi yo‘l tanlandi;
- `reply`: tanlangan matn.

Shuning uchun `rule_matched=false` bo‘lishi javob yuborilmaydi degani emas. Standart, jadval yoki greeting fallback mavjud bo‘lsa, `will_reply=true` bo‘ladi.

## DM yuborish zanjiri
Telethon private update → account/chat state tekshiruvi → `select_personal_reply` → tarif/kunlik kvota → DB outbox → userbot MTProto `send_message` → sent/failed/unknown log. Kalit-so‘zga mos kelmaganligi sababli event tashlab yuborilmaydi.
