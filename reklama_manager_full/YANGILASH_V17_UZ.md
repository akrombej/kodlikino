> Arxiv: v17 yangilash yo‘riqnomasi. Hozirgi reliz uchun `YANGILASH_V18_UZ.md` dan foydalaning.

# Reklama Manager v17.0.0 yangilash

## Yangilashdan oldin
1. Bot/serverni to‘xtating.
2. `data/` ichidagi SQLite DB va `.env` faylini alohida saqlang.
3. Telethon sessiyalari va foydalanuvchi media fayllarini o‘chirmang.
4. Eski loyiha papkasini arxivlab qo‘ying.

## Termux orqali o‘rnatish
ZIP faylni Android `Download` papkasiga joylang, so‘ng:

```bash
cd /storage/emulated/0/yanami
unzip -o /storage/emulated/0/Download/Reklama_Manager_v17.zip -d /storage/emulated/0/yanami
cd /storage/emulated/0/yanami/reklama_manager_full
python -m pip install -r requirements.txt
bash scripts_validate.sh
bash start.sh
```

Agar loyiha papkangiz boshqa joyda bo‘lsa, `cd` yo‘lini o‘sha joyga moslang. `.env`, `data/`, Telegram sessiyalari va media kataloglarini eski nusxadan saqlang. Birinchi startda DB migratsiyasi eski `queued` buyurtmalarni `active` holatga o‘tkazadi; navbat va 100 ta global limit ishlatilmaydi. Auto-obuna endi faqat aniq rozilik bilan yoqiladi: oldingi versiyada standart holat sabab yoqilib qolgan akkauntlarda u o‘chiq ko‘rinadi. Auto-obunani ishlatmoqchi bo‘lgan foydalanuvchi Profil bo‘limida uni qayta yoqishi kerak.

## Muhim
- Bot avtomatik administrator bo‘lishi uchun buyurtma egasining ulangan Telegram akkauntida creator yoki `add_admins` vakolati bo‘lishi kerak.
- Broadcast uchun `python-multipart` requirements orqali o‘rnatiladi.
- DB eksport maxfiy ma’lumotlarni o‘z ichiga olishi mumkin.
- Telegram serveridagi auto-admin, `chat_member` hodisalari, media broadcast va Android Termux ishga tushirishini real bot/guruh bilan alohida tekshiring.
