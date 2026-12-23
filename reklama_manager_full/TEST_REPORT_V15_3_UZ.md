# Reklama Manager v15.3 — tekshiruv hisoboti

Sana: 2026-11-27

## Avtomatlashtirilgan tekshiruv

- `bash scripts_validate.sh`: PASS.
- Python testlari: **96/96 PASS**.
- Python `compileall`: PASS (`scripts_validate.sh` tarkibida).
- Inline JavaScript sintaksisi: PASS.
- Web App strukturasi va navigatsiyasi: PASS.
- Subscriber campaign mustaqil sahifasi va modalga qaytib ketmasligi: PASS.
- Obunachi kampaniyasi API/DB/huquqlar va Telegram event kontrakti: PASS.
- Profil, akkaunt va login qaytish oqimi: PASS.
- DM mantiqi, tariflar, notification va MTProto kontrakti: PASS.
- DM navbati, takroriy update, 24 soatlik first-only qayta ochilishi va `every_message` rejimi: PASS.
- 200 ta salomlashuv iborasi, kalit-so‘z ustuvorligi, jadval/timezone, bo‘sh shablonlardan xavfsiz fallback: PASS.
- Eski `all` qoidalarini ma’lumotni yo‘qotmasdan arxivlash/migratsiya: PASS.
- Chromium/Playwright brauzer smoke testlari: PASS; Telegram va Web API javoblari testda mock qilingan.

## DM javob ustuvorligi

1. Foydalanuvchi yaratgan aniq kalit-so‘z qoidasi.
2. 200 ta tayyor salomlashuv yoqilgan va ibora mos bo‘lsa, maxsus salomlashuv javobi.
3. Ish jadvali yoqilgan bo‘lsa, ish yoki ishdan tashqari javob.
4. Qolgan holatlarda yagona Standart javob. Jadvaldagi tanlangan matn bo‘sh bo‘lsa, Standart javob zaxira bo‘ladi; bo‘sh salomlashuv matni keyingi bosqichga o‘tadi.

`all` qoidalari endi yangi yaratilmaydi. Eski yozuvlar o‘chirib yuborilmaydi, nofaol arxivlanadi. Standart javob hali standart qiymatda turgan foydalanuvchida eski `all` javobi Standart javobga ko‘chiriladi; foydalanuvchining o‘zi yozgan Standart matn ustidan yozilmaydi.

## Birinchi xabar siyosati

Standart rejim — `first_only`: bitta shaxsiy suhbatda bir javob. Ketma-ket kelgan xabarlar 24 soatlik jimlik davrini yangilaydi, shu sababli bot suhbat davomida qayta-qayta javob bermaydi. 24 soat jimlikdan keyingi xabar yangi suhbatni ochadi. `every_message` alohida yoqilishi mumkin, ammo tarif va kunlik limitlar baribir amal qiladi. Yuborilishi noaniq qolgan xabarlar avtomatik qayta yuborilmaydi.

## Sinov chegarasi

DM outbox transporti fake Telethon client orqali tekshirildi. Playwright Chromium sinovi Web API va Telegram initData'ni mock qiladi. Haqiqiy Telegram hisobidan tashqi test kontaktdan xabar yuborib, javobni qabul qilish — ushbu build muhitida bajarilmadi; o‘rnatilgach alohida test akkaunt bilan tekshirish kerak.

## Ma’lumotlarni himoya qilish

Yangilash arxiviga `.env`, SQLite baza, `APP_MASTER_KEY`, `data/`, media yoki Telethon sessiyalari kiritilmagan. Yangilash additive migratsiyalardan foydalanadi; mavjud ma’lumotlarni o‘chirish talab qilinmaydi.
