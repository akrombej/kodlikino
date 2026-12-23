# Reklama Manager v15.7 — Telegram ulanishi va kampaniya yakunida takliflarni yopish

## Telegram akkaunt ulash
- Connect tugmasi endi xavfsiz `/connect#ticket` sahifasiga shu WebView ichida navigatsiya qiladi; `openLink()` chaqiruvi uchun fetch tugagandan keyin yo‘qolishi mumkin bo‘lgan Android user-gesture holatiga tayanmaydi.
- `/api/connect-ticket` majburiy guruh gate management ro‘yxatiga qo‘shildi: sessiya ulashga ruxsat bor, ammo asosiy operatsion API'lar hanuz majburiy guruhni tekshiradi.
- `TG_API_ID` yoki `TG_API_HASH` yo‘q bo‘lsa, ulash tugmasi umumiy xato bilan jim qolmaydi; server aniq konfiguratsiya xabarini qaytaradi.
- `APP_MASTER_KEY` 64 belgili hex yoki 32 baytli URL-safe Base64 formatida qabul qilinadi. Mavjud matnli kalit almashtirilmaydi; yangi kalit yaratish yoki sessiyalarni qayta shifrlash talab qilinmaydi.
- Eski saqlangan akkaunt qatori bo‘lsa ham foydalanuvchi qayta ulashni boshlashi mumkin.

## Kampaniya yakunida yig‘ishni to‘xtatish
- Scheduler, `/start` va middleware yuborgan har bir yangi majburiy-guruh taklifi message ID bilan tarix jadvalida saqlanadi.
- Maqsad to‘lganda tarixga yozilgan bot taklif xabarlari tahrirlanib, Join/Check tugmalari olib tashlanadi.
- Target to‘lishi va taklif yuborish bir vaqtda sodir bo‘ladigan race holati ham send tugashi bilan qayta tekshiriladi; to‘lib bo‘lgan buyurtma taklifi shu zahoti yopiladi.
- Scheduler har 15 soniyalik aylanishda full/paused/completed buyurtmalardagi qolgan takliflarni qayta tekshiradi.
- Full order yangi Free foydalanuvchiga majburiy-guruh taklifi sifatida berilmaydi. Yangi takliflar faqat haqiqiy bo‘sh joy ochilganda yuboriladi.
- Maqsad allaqachon to‘lganida eski xabar yoki tashqi havola orqali kirgan qo‘shimcha odamlar pullik natijani oshirmaydi; statistikada gate-only a’zolar alohida ko‘rsatiladi. Bo‘sh joy ochiq bo‘lsa, haqiqiy yangi a’zolik bo‘sh joyni to‘ldirishi mumkin.

## Ma’lumotlar xavfsizligi
- Migratsiya faqat yangi `subscriber_gate_prompt_history` jadvalini qo‘shadi.
- `.env`, APP_MASTER_KEY, SQLite baza, media va Telethon sessiyalar o‘chirilmaydi yoki almashtirilmaydi.
