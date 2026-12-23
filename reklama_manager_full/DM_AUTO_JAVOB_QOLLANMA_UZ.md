# DM Auto Javob — Telethon userbot

Shaxsiy DM avtomatik javobi Telegram Business/Chat Automation orqali emas, Profil bo‘limida egasi ulagan Telegram akkauntining Telethon/MTProto sessiyasi orqali ishlaydi.

1. Profil → Telegram akkaunt orqali o‘z akkauntingizni ulang.
2. DM → Avto javobni yoqing.
3. Standart javob matnini kiriting yoki kalit so‘z qoidalarini yarating.
4. Kiruvchi shaxsiy xabarni ulangan userbot kuzatadi; qoidalar va limit tekshiriladi; javob navbatga tushadi va shu akkauntdan yuboriladi.
5. Operator chatda qo‘lda javob bersa, chat sozlangan muddatga pauzaga tushadi.

Guruhdagi reply alohida MTProto listener orqali ishlaydi va faqat foydalanuvchining o‘z xabarlariga reply holatini kuzatadi. Telegram FloodWait va boshqa cheklovlar hurmat qilinadi; avtomatik qayta urinishlar limitlangan.

**Xavfsizlik:** userbot sessiyasi maxfiy autentifikatsiya ma’lumotidir. Faqat o‘zingizga tegishli akkauntni ulang. Parol, OTP, PIN yoki sessiya stringini hech kimga yubormang.


## Ish vaqti jadvali (v12)

DM → Shaxsiy xabarlar → Ish vaqti jadvali bo‘limida har kuni, faqat ish kunlari yoki faqat dam olish kunlarini tanlang. Ochilish va yopilish vaqtlarini belgilang; `Asia/Tashkent` O‘zbekiston uchun standart vaqt mintaqasidir. Ish vaqti va undan tashqari javob matnlari alohida saqlanadi.

Standart javob matni esa mos maxsus qoida yoki yoqilgan salomlashuv topilmagan xabarlarga ishlaydi. Yoqiladigan 200 ta tayyor salomlashuv kalit so‘zi alohida switch bilan boshqariladi. Switch o‘chiq bo‘lsa, greeting ro‘yxati tekshirilmaydi.

Javob tanlash tartibi: foydalanuvchi kalit-so‘z qoidasi → yoqilgan 200 salomlashuv → ish jadvali javobi → `all` catch-all → standart javob. Jadval rejimi o‘chiq bo‘lsa, standart javob ishlaydi. Batafsil qoidalar `DM_JADVAL_V12_UZ.md` da.
