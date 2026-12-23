# Reklama Manager v16.6.0 — Auto Clock

## Yangi modul
- Profil → Auto Clock bo‘limi qo‘shildi. U mavjud, shifrlangan Telethon sessiyasidan foydalanadi; qo‘shimcha login yoki alohida sessiya ochmaydi.
- Telegram profilidagi familiya maydonining oxiriga tanlangan Unicode raqam uslubidagi joriy vaqt qo‘shiladi. Vaqt daqiqa chegarasida yangilanadi. Telegram `@username`, avatar va profil rasmi o‘zgartirilmaydi.
- Raqam ko‘rinishlari: Oddiy, Bold, Double-struck, Sans-serif, Sans-serif Bold, Monospace va Fullwidth. 12/24 soat formati hamda vaqt mintaqasi tanlanadi.
- Free tarifida bio: `Ushbu soat @botusername orqali o‘rnatildi`. Premium tarifida atributsiya yozuvi bo‘lmaydi va foydalanuvchining asl bio matni saqlanadi. Tarif yangilanishi scheduler tomonidan tekshiriladi.
- Auto Clock o‘chirilganda asl ism, familiya va bio tiklanadi. Faol paytda foydalanuvchi qo‘lda qilgan profil tahrirlari keyingi sinxronlashda hisobga olinadi.
- Internet uzilishi, FloodWait, server qayta ishga tushishi va akkaunt uzilishi uchun retry/restore holatlari qo‘shildi.
- Auto Clock ma’lumotlari alohida `auto_clock_settings` jadvalida saqlanadi; mavjud foydalanuvchi yozuvlari va shifrlangan sessiyalar o‘zgartirilmaydi.

## Mavjud funksiyalar
- Reklama rejalari, kampaniyalar, DM userbot, Auto-obuna, missiyalar, login/QR, Premium va admin bo‘limlari mavjud kod holatida saqlab qolindi.

## Tekshiruv
- Auto Clock bo‘yicha 13 ta unit test qo‘shildi.
- To‘liq `scripts_validate.sh` va mavjud unit testlar bajarilishi kerak. Haqiqiy Telegram akkauntida live sinov serverdagi Telegram API kalitlari va ulangan test akkaunt bilan alohida tasdiqlanadi.
