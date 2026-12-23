# Reklama Manager v18.0.0 — Android Termux yangilash

## Yangilashdan oldin
1. Bot va server jarayonini to‘xtating.
2. `.env` faylini saqlang (ayniqsa `BOT_TOKEN`, `APP_MASTER_KEY`, `API_ID`, `API_HASH`, `APP_URL`, `ADMIN_IDS`).
3. `data/` katalogidagi SQLite DB, shifrlangan Telethon sessiyalari, yuklangan media va foydalanuvchi fayllarini alohida nusxalang.
4. Eski loyiha papkasini arxivlang. ZIP ichidagi source fayllari runtime DB yoki `.env` o‘rnini bosmaydi.

## Termux orqali o‘rnatish
ZIP faylni Android `Download` papkasiga joylang:

```bash
cd /storage/emulated/0/yanami
unzip -o /storage/emulated/0/Download/Reklama_Manager_v18.zip -d /storage/emulated/0/yanami
cd /storage/emulated/0/yanami/reklama_manager_full
python -m pip install -r requirements.txt
bash scripts_validate.sh
bash start.sh
```

Agar loyiha papkangiz boshqa joyda bo‘lsa, `cd` yo‘lini moslang. ZIP yangilangandan keyin `.env` va eski `data/` nusxasini qayta joylang. `APP_MASTER_KEY` o‘zgarmasligi shart: u o‘zgarsa, oldingi shifrlangan Telethon sessiyalarini ochib bo‘lmasligi mumkin.

## v18 migratsiyasida Auto-obuna
- Yangi foydalanuvchilar Auto-obunani ON holatida oladi.
- v17 da Auto-obunani ongli ravishda OFF qilgan foydalanuvchilar OFF qoladi.
- Eski `OFF` faqat oldingi standart qiymat bo‘lib, foydalanuvchi ongli tanlov qilmagan bo‘lsa, migratsiya ON qiladi.
- Userbot sessiyasi ulangan bo‘lsa bot majburiy guruhga qo‘shadi; Telegram akkaunti ulanmagan bo‘lsa, foydalanuvchi guruhga qo‘lda qo‘shilishi mumkin.
- Free foydalanuvchi uchun Auto-obuna ON/OFF bo‘lishidan qat’i nazar faol majburiy guruhga a’zolik shart. Guruhdan chiqib ketsa, ON bo‘lsa bot qayta qo‘shishga urinadi; OFF bo‘lsa o‘zi qayta qo‘shiladi.

## Ishga tushgandan keyin tekshirish
1. `/start` matnida standart Auto-obuna ON deb ko‘rsatilishini tekshiring.
2. Test guruhda 1/1 yoki 2/2 maqsadli kampaniya yarating va retention'ni bir necha kun qilib belgilang.
3. A’zo chiqib ketishi bilan Auto ON va ulangan akkauntda qayta qo‘shilishni, bot xabaridagi OFF tugmasini sinang.
4. Ikkinchi test foydalanuvchida Auto OFF qiling, u chiqqanda bot qayta qo‘shmasligini va bo‘sh joy boshqa mos a’zo bilan to‘lishini tekshiring.
5. Yangi Free foydalanuvchi hamda guruhda allaqachon bor foydalanuvchi bilan Web App gate'ni tekshiring.
6. Auto join, Telegram FloodWait, akkaunt limiti va bot admin huquqi xatolarida sozlama o‘z-o‘zidan OFF bo‘lmasligini tekshiring.

## Muhim cheklov
`bash scripts_validate.sh` lokal kod testidir; u haqiqiy Telegram serverida `chat_member` update yetib kelishini, Telethon join huquqini yoki Android qurilmada tunnel/server ish holatini kafolatlamaydi. Ishlatishdan oldin test guruh va alohida test akkauntlarda live tasdiqlang. Telegram akkauntning guruh/kanal limitlari, privacy yoki flood cheklovlari userbot joinni rad qilishi mumkin; bunday vaziyatda bot Auto-obuna tanlovini o‘zgartirmaydi va foydalanuvchiga qo‘lda qo‘shilish yo‘lini ko‘rsatadi.
