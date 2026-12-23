# Reklama Manager v17 — Admin markazi qo‘llanmasi

## DB eksport
1. Web App → Admin markazi → DB eksport.
2. «DB eksport qilish va bot chatiga yuborish» tugmasini bosing.
3. Bot sizga SQLite backupni ZIP hujjati sifatida shaxsiy chatga yuboradi.
4. Katta fayl 45 MB qismlarga bo‘linadi. Qismlar tartib raqami bilan yuboriladi; barcha qismlarni saqlang. Termux’da ularni bitta ZIPga birlashtirish: `cat backup.part001 backup.part002 > backup.zip` (haqiqiy fayl nomlarini ishlating), keyin `unzip backup.zip`.
5. Eksport ichida foydalanuvchi ma’lumotlari va shifrlangan Telegram sessiya yozuvlari bo‘lishi mumkin. Uni begonalarga yubormang.

## Broadcast
1. Admin markazi → Broadcast.
2. Auditoriyani tanlang: barcha, Premium, Free, akkaunti ulangan yoki ulanmagan.
3. Xabar turini tanlang: matn, rasm, video, GIF/animatsiya, audio, voice yoki hujjat.
4. Media uchun bitta fayl tanlang va caption yozing (1024 belgigacha). Matnli xabar 4096 belgigacha.
5. Auditoriya sonini tekshiring.
6. «Telegramda test ko‘rish» tugmasi xabarni faqat adminning o‘z bot chatiga yuboradi.
7. Darhol yuboring yoki mahalliy vaqt bo‘yicha rejalashtiring.
8. Broadcast tarixida yuborilgan, xato va o‘tkazib yuborilganlar ko‘rsatiladi. Yuborish boshlanganidan keyin «To‘xtatish» hali yuborilmaganlarni to‘xtatadi.

## Hozirgi chegaralar
- Bir broadcastda bitta media fayl + caption yoki faqat matn yuboriladi. Bir nechta faylli albom, inline tugmalar, formatlash muharriri va A/B test bu relizda yo‘q.
- Telegram botni bloklagan foydalanuvchilar `skipped` sifatida qayd qilinadi.
- Server uzilishi vaqtida Telegram xabarni qabul qilgan-qilmagani aniqlanmasa, tizim uni `unknown` deb belgilaydi va dublikat yuborish xavfini oldini olish uchun avtomatik takrorlamaydi.
