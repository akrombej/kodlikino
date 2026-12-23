# v16.6.0 yangilash qo‘llanmasi

1. Yangi arxivni eski loyiha papkasiga chiqarishdan oldin loyiha papkasi va `data/` katalogining zaxira nusxasini oling.
2. Yangi arxivning ichidagi `reklama_manager_full/` fayllarini loyihaning mavjud papkasiga yangilang. `data/`, `.env`, `APP_MASTER_KEY`, media va mavjud Telethon sessiya ma’lumotlarini o‘chirmang yoki almashtirmang.
3. `requirements.txt` dagi mavjud paket versiyalarini yangilang (Auto Clock qo‘shimcha uchinchi tomon paketini talab qilmaydi).
4. Serverni qayta ishga tushiring. `auto_clock_settings` jadvali `init_db()` orqali avtomatik yaratiladi; eski jadvallar va Telegram sessiyalari saqlanadi.
5. Bot username aniqlanishi uchun `BOT_USERNAME` ni botning haqiqiy username qiymatiga sozlash tavsiya etiladi. `BOT_TOKEN` ishlayotgan bo‘lsa, tizim username’ni Telegramdan ham aniqlashga urinadi.
6. Web App → Profil → Auto Clock sahifasida shrift, vaqt formati va vaqt mintaqasini tanlang. Telegram akkauntingiz ulangan bo‘lishi shart.
7. Auto Clock’ni yoqing. Avval joriy Telegram ism/familiya/bio saqlanadi, so‘ng vaqt darhol qo‘shiladi.

## Muhim
- Loyiha yangilanishida `.env`, `APP_MASTER_KEY`, `data/` va Telethon sessiyalarini saqlang.
- Auto Clock `@username` ni o‘zgartirmaydi, familiya maydonidagi ko‘rinadigan ismga vaqt qo‘shadi.
- Free tarif bio’ga bot manzilini qo‘shadi; Premium’da qo‘shmaydi. O‘chirilganda avvalgi profil qaytariladi.
- Telegram profil maydonlari API cheklovlariga bo‘ysunadi. FloodWait yoki tarmoq xatosi bo‘lsa modul kutadi va qayta urinadi.
- Serverda haqiqiy Telegram sinovi uchun o‘zingizning test akkauntingiz bilan Auto Clock’ni yoqib, keyingi daqiqadagi yangilanish, Premium/Free almashinuvi va o‘chirishdan keyingi tiklashni tekshiring.
