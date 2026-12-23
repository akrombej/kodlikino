# Reklama Manager v18 — biznes qoidalari va release sinov rejasi

## 1. Auto-obuna tanlovi
- Yangi foydalanuvchida `auto_subscribe=1`, `auto_subscribe_consent=1`.
- Foydalanuvchi OFF tugmasini bosganda `auto_subscribe=0` va `auto_subscribe_consent=1`; keyingi migratsiya uni avtomatik ON qilmaydi.
- Legacy v17 yozuvlarida `consent=0` bo‘lsa, bu eski default qiymat va ongli tanlov emas: v18 uni ON qiladi.
- Auto-obuna ON bo‘lsa, ulangan userbot faol majburiy guruhga qo‘shadi. Auto-obuna ON bo‘lish foydalanuvchini Web App gate'dan ozod qilmaydi.
- Auto-obuna OFF bo‘lsa, userbot qo‘shmaydi va chiqib ketganda qayta qo‘shmaydi; foydalanuvchi qo‘lda a’zo bo‘ladi.

## 2. Chiqib ketish va qayta qo‘shilish
1. Bot `chat_member` update orqali hisobga olingan a’zoning chiqishini qayd qiladi.
2. Agar retention kontrakti amal qilsa, active count kamayadi va qolgan muddat saqlanadi.
3. Auto-obuna ON + akkaunt ulangan: bot shu userni birinchi navbatda userbot orqali qayta qo‘shishga urinadi. Bot API a’zolikni tasdiqlasa, joy qayta to‘ladi va bot foydalanuvchiga qayta qo‘shilganini, xohlasa Auto-obunani o‘chirishi mumkinligini bildiradi.
4. Auto-obuna OFF, akkaunt ulanmagan, akkauntda guruh limiti to‘lgan yoki Telegram vaqtinchalik joinni rad etsa: bot Auto-obuna tanlovini o‘zgartirmaydi. Qo‘lda qo‘shilish yo‘riqnomasi beriladi va boshqa mos foydalanuvchi uchun bo‘sh slot ochiq qoladi.
5. Qayta qo‘shilish yoki yangi foydalanuvchi bilan to‘ldirish retention deadline'ini qayta boshlamaydi.
6. Retention muddati tugasa, kampaniya yakunlanadi va keyingi chiqish yangi joy ochmaydi.

## 3. Majburiy obuna darvozasi
- Slot bo‘sh bo‘lgan active/retaining buyurtma Free foydalanuvchilar uchun gate bo‘ladi.
- Darvoza Auto-obuna yoqilgan/o‘chirilganiga va shaxsiy Telegram akkaunti ulanganiga qarab chetlab o‘tilmaydi.
- Telegram Bot API guruhda `member`, `administrator`, `creator` yoki a’zo sifatida ko‘rsatilgan restricted holatini tasdiqlasa, foydalanuvchi o‘tadi. `left`, `kicked` yoki membership false bo‘lsa, gate yopiq qoladi.
- Guruhda avvaldan turgan, lekin loyiha bazasida yozilmagan odam ham Bot API bilan tekshiriladi va a’zo bo‘lsa o‘tadi; u oldindan mavjud gate-only a’zo sifatida yoziladi, pullik yangi a’zo qilib ko‘rsatilmaydi.
- Buyurtma boshlanganidan keyin guruhga kirgan gate-only foydalanuvchi keyinchalik bo‘sh joy yuzaga kelsa, `target_eligible=1` asosida hisobga ko‘tarilishi mumkin.
- Web App API uchun membership javobi keshlangan eski 45 soniyalik holatdan olinmaydi. Telegram tekshiruvida xato bo‘lsa, xavfsiz yo‘l — kirishni rad etish.
- Premium va admin gate istisnolari saqlanadi.

## 4. Hisob va parallel holatlar
- Bitta campaign ichida user unique; qayta qo‘shilish `join_events` tarixini oshiradi, lekin active targetni faqat joy bo‘sh bo‘lgandagina to‘ldiradi.
- Oldingi a’zo qaytib kelishi va boshqa yangi a’zoning slotni egallashi bir vaqtda yuz bersa, DB transaction va pending reservation hisobni targetdan oshirmaydi.
- Bir user bir vaqtning o‘zida boshqa live kampaniyaning pending invitation'iga bog‘lanmaydi.
- Eski kampaniya gate promptlari maqsad to‘lganda yopiladi; bo‘sh joy qayta ochilgach yangi prompt yaratiladi.
- Auto-sub queue qayta qo‘shiladigan userlarni odatiy yangi-a’zo cooldown'dan alohida ko‘radi.

## 5. UI va matnlar
- `/start` standart Auto-obuna ON ekanini aniq aytadi.
- Qayta qo‘shilgandan so‘ng `Auto-obunani o‘chirish` tugmasi foydalanuvchi roziligini qaytarish yo‘li hisoblanadi.
- Auto-obuna ON, lekin Telethon join muvaffaqiyatsiz bo‘lsa, xabarda sozlama ON qolganligi va qo‘lda qo‘shilish varianti aytiladi.
- Auto-obuna OFF bo‘lsa, foydalanuvchi o‘zi qo‘shilishi kerakligi, bo‘sh joy boshqa a’zo bilan to‘lishi va Free foydalanish uchun a’zolik talab qilinishi aytiladi.
- Profilning bo‘limlari: Telegram va avtomatlashtirish; Hisob va tarif; Xavfsizlik va yordam.

## 6. Release test gate
- `python -m compileall -q app tests`
- `python -m unittest discover -s tests -v`
- `scripts_validate.sh` (shu jumladan HTML/JS structural contract check)
- Legacy DB migratsiyasi, default ON va explicit OFF saqlanishini tekshirish.
- Qayta qo‘shilish, OFF bo‘lgan foydalanuvchi uchun boshqa a’zo bilan refill, retention deadline va racing join unit testlari.
- 1000 ta vaziyatning qoidalar matritsasi `reports/V18_AUTO_SUB_RETENTION_1000_EDGE_CASES.csv` da. Bu scenario inventory; har bir qatorning live Telegramda bajarilgan test ekanini anglatmaydi.
- Live sinovlar: ikkita test akkaunt, ochiq test guruh, bot admin huquqlari, `chat_member` update, Auto ON rejoin, OFF replacement, Bot API membership verify, Web App gate va Android Termux yangilash.
