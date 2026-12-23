# v19 ga yangilash — Termux

1. Avval eski loyiha papkasini va uning `data/`, `.env` hamda Telethon sessiya fayllarini zaxiralang. v19 arxivini eski papka ustiga chiqarishdan avval DB va sessiyani saqlash muhim.
2. ZIP faylini `/storage/emulated/0/Download/Reklama_Manager_v19.zip` manziliga joylang.
3. Termux’da:

```bash
cd /storage/emulated/0/yanami
unzip -o /storage/emulated/0/Download/Reklama_Manager_v19.zip -d /storage/emulated/0/yanami
cd /storage/emulated/0/yanami/reklama_manager_full
bash scripts_validate.sh
bash start.sh
```

4. `.env` ichidagi `BOT_TOKEN`, `API_ID`, `API_HASH`, `APP_MASTER_KEY`, `APP_URL` va `ADMIN_IDS` qiymatlarini saqlang. Loyiha `.env` faylini yangidan yaratib yubormasligi uchun zaxira nusxadan tiklang.
5. Web App’ni Telegram bot menyusidan qayta oching. Auto-obuna holatini Profil → Auto-obuna bo‘limida tekshiring. Ilgari o‘zingiz `OFF` qilgan bo‘lsangiz, migratsiya bu tanlovni saqlaydi.
6. Jonli qayta qo‘shilish sinovi uchun kichik test guruhida bitta ulangan sinov akkaunti bilan Auto-obuna `ON` holatda a’zo bo‘ling, guruhdan chiqing va botning qayta qo‘shishini kuzating. Keyin Auto-obunani `OFF` qilib qayta sinang — bot userbot orqali kirmasligi kerak.

**Eslatma:** v19 arxivi DB va sessiya ma’lumotlarini zaxiralashni o‘rnini bosmaydi. Telegram `FloodWait` javobini chetlab o‘tmaydi; bot belgilangan vaqt o‘tishini kutadi.
