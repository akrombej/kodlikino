# Reklama Manager v18.0.0 — Auto-obuna va retention oqimi

## Auto-obuna
- Yangi foydalanuvchilar uchun Auto-obuna default `ON` qilindi (DB schema va migratsiya).
- v17 bazasidan migratsiyada foydalanuvchining ongli `OFF` tanlovi saqlanadi; tanlov qilmagan eski standart-OFF yozuvlari ON ga o‘tadi.
- `/start` da standart ON, ulangan shaxsiy akkaunt orqali avtomatik qo‘shilish, guruhdan chiqilganda qayta qo‘shilish, foydalanuvchining OFF tugmasi va Free tarif a’zolik talabi tushuntiriladi.
- Qayta qo‘shilish navbati retention davridagi bo‘sh joylarni tekshiradi va yangi a’zolik uchun ishlaydigan 90 soniyalik cooldown qayta qo‘shilishni to‘smasligi uchun undan ajratildi.
- Userbot join muvaffaqiyatining o‘zi yetarli emas: Bot API a’zolikni mustaqil tasdiqlagachgina natija sanaladi.
- Telegram xatolari, FloodWait va kanal limiti foydalanuvchi tanlovini avtomatik OFF qilmaydi; cooldown qo‘llanadi va sozlama ON qoladi.

## Retention paytida joyni qayta to‘ldirish
- Maqsad birinchi marta to‘lganda retention vaqti bir marta belgilanadi. Shu davrda hisobga olingan a’zo chiqsa, kampaniya bo‘sh joyni qayta to‘ldirish uchun yana ochiladi.
- Auto-obuna ON va ulangan akkaunt: avval shu a’zo userbot orqali qayta qo‘shiladi. Muvaffaqiyatda foydalanuvchiga qayta qo‘shilganligi va Auto-obunani o‘chirish tugmasi yuboriladi.
- Auto-obuna OFF, akkaunt ulanmagan yoki userbot qo‘shila olmagan holat: bot foydalanuvchiga qo‘lda qo‘shilish imkonini beradi; slot boshqa mos foydalanuvchi bilan to‘ldiriladi.
- Qayta qo‘shilish muvaffaqiyatsiz bo‘lgani uchun Auto-obuna foydalanuvchi roziligisiz OFF qilinmaydi. Vaqtinchalik xato xabarida sozlama holati ochiq aytiladi.
- Gate ochiq paytda barcha Free foydalanuvchilarga bir xil tekshiruv qo‘llanadi. Guruh a’zosi Bot API orqali tekshirilgach o‘tadi; a’zo bo‘lmagan foydalanuvchiga gate prompt yuboriladi.
- Web App ruxsati uchun avvalgi 45 soniyali membership cache olib tashlandi; faol kampaniya a’zoligi real Bot API chaqiruvi bilan tekshiriladi.
- Kampaniya davomida qo‘shilgan, gate-only sifatida qayd etilgan kishi bo‘sh joy ochilganda darhol pullik maqsad hisobiga ko‘tarilishi mumkin. Buyurtma faol bo‘lishidan oldin a’zo bo‘lganlar `target_eligible=0` bo‘lib qoladi va sun’iy hisobga qo‘shilmaydi.
- Bir nechta parallel tekshiruvlar uchun pending slot atomik band qilinadi; so‘nggi joyni boshqa foydalanuvchi egallab bo‘lsa, eskirgan taklif Web App kirishiga ruxsat bermaydi.

## Web App va menyu
- Telegram akkaunti ulanmagan bo‘lish majburiy obunadan ozod qilmaydi; foydalanuvchi qo‘lda a’zo bo‘lishi mumkin.
- Auto-obuna ON bo‘lishi gate'ni chetlab o‘tmaydi. Premium va administrator istisnolari saqlangan.
- Profil menyusi `Telegram va avtomatlashtirish`, `Hisob va tarif`, `Xavfsizlik va yordam` guruhlariga ajratildi; mavjud `data-profile-open` amallari saqlab qolindi.
- Auto-obuna va obunachi kampaniyalarining matnlari yangi retention-to‘ldirish qoidasiga moslashtirildi.
- Versiya marker `18.0.0` / `V18.0 · USERBOT` ga yangilandi.

## Sinov chegarasi
Avtomatlashtirilgan testlar lokal kod, migratsiya, hisoblash, API contract va UI markup qoidalarini tekshiradi. Haqiqiy Telegram join/leave update, Telethon akkaunt cheklovlari, bot adminligi, Android Termux va browser/device sinovlari live muhitda alohida tasdiqlanishi kerak. 1000 qatorli CSV — qoida matritsasi, avtomatik bajarilgan 1000 ta test emas.
