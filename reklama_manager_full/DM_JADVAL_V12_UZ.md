# DM Auto Javob — jadval va javob tanlash qoidalari (v12)

## Sozlamalar

- `personal_schedule_enabled`: ish vaqti jadvalini yoqadi/o‘chiradi. Standart holati — o‘chiq; v11 dagi xatti-harakat saqlanadi.
- `personal_schedule_mode`: `every_day`, `weekdays`, `weekends`. Ish kunlari Dushanba–Juma, dam olish kunlari Shanba–Yakshanba.
- `personal_work_start` / `personal_work_end`: `HH:MM` ko‘rinishidagi mahalliy vaqt. Boshlanish va tugash teng bo‘lsa, tanlangan kun to‘liq ish vaqti sanaladi. Masalan, 22:00–06:00 tungi smena ham qo‘llanadi.
- `personal_timezone`: IANA vaqt mintaqasi. Standart `Asia/Tashkent`; `Europe/Moscow`, `UTC` kabi ZoneInfo nomlari ham qabul qilinadi.
- `personal_work_reply`: tanlangan kunlarda belgilangan ochilish-yopilish oralig‘ida yuboriladigan matn.
- `personal_off_reply`: jadvaldan tashqarida yoki tanlanmagan kunlarda yuboriladigan matn.
- `personal_greetings_enabled`: yoqilsa `app/dm_greetings.py` ichidagi 200 ta tayyor salomlashuv iborasi ishlaydi; o‘chiq bo‘lsa bu ro‘yxat umuman tekshirilmaydi. Salomlashuvga `personal_text` javobi yuboriladi.
- `personal_text`: jadval o‘chiq bo‘lsa yoki yuqoridagi maxsus javob topilmasa ishlatiladigan standart javob.

## Javob tanlash ustuvorligi

1. Suhbat pause/operator/istisno holatida bo‘lsa javob yuborilmaydi.
2. Faol foydalanuvchi yaratgan aniq kalit-so‘z qoidalari (contains/exact/starts_with) tekshiriladi. Eng yuqori priority birinchi.
3. `personal_greetings_enabled=1` bo‘lsa, 200 tayyor salomlashuv kalit so‘zi tekshiriladi.
4. `personal_schedule_enabled=1` bo‘lsa, vaqt mintaqasi va kun rejimi bo‘yicha `personal_work_reply` yoki `personal_off_reply` tanlanadi.
5. Faol `all` qoida zaxira qoida sifatida tekshiriladi; u jadval javobini bosib ketmaydi.
6. Hech biri mos kelmasa `personal_text` yuboriladi.
7. Yakunda tarif kvotasi, chat limiti, idempotency va outbox tekshiruvlari ishlaydi.

## UI

DM → Shaxsiy xabarlar ichida `Ish vaqti jadvali` kartasi qo‘shildi. Kun turi, ochilish/yopilish vaqti, IANA timezone, ish vaqtidagi javob, ish vaqtidan tashqari javob va 200 kalit-so‘z switchi shu yerda boshqariladi. Matn tugmalari modal orqali saqlanadi. Sozlamalar `/api/dm/settings` orqali serverda tekshiriladi va SQLite `dm_settings` jadvaliga yoziladi.

## Migratsiya

`db.init_db()` mavjud `dm_settings` jadvaliga faqat yangi ustunlarni `ALTER TABLE ADD COLUMN` bilan qo‘shadi. Eski `personal_text`, qoidalar, chat holatlari, outbox, foydalanuvchi va shifrlangan Telethon sessiyalari o‘chirilmaydi. Mavjud akkauntlar jadvaliga tegilmaydi.

## Pullik xizmat va tashqi bog‘liqlik

Yangi pullik API, Telegram Business yoki qo‘shimcha obuna qo‘shilmagan. Jadval `zoneinfo` standart Python kutubxonasidan foydalanadi.
