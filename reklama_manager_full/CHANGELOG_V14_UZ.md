# v14 changelog

- Private DM va group reply uchun persistent outbox yuborish yo‘li mustahkamlandi.
- Group reply event handler ichidagi kutish/yuborish olib tashlandi; alohida worker qo‘shildi.
- Telegram FloodWait/SlowMode to‘liq penalty vaqtiga rioya qiladi.
- Definite failure/cancel quota reservationni atomik qaytaradi; unknown send qaytarmaydi.
- Manual operator pause queued private replylarni bekor qiladi.
- Group listener eski klientdan detach qilinadi.
- Fon worker kutilmagan exceptiondan keyin nazorat bilan qayta ishga tushadi; eski sending lease `unknown` holatiga o‘tkaziladi.
- Daily quota/statistika foydalanuvchi timezone’iga moslashtirildi.
- 500 ta DM yuborish ssenariysi va katalog nazorati qo‘shildi.
- V12 jadvali, 200 greeting switch, user keyword rules, fallback, delay, reply-to, Free/Trial/Premium va userbot transport saqlandi.
