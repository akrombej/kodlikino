# Reklama Manager v22.0.0 - Test hisobot

## Yakuniy natijalar
- `bash scripts_validate.sh`: **202 Python unit/integratsion test bajarildi; OK (7 ta ixtiyoriy brauzer/login testi umumiy rejimda skip)**.
- Auto Clock bo‘yicha **22 ta maxsus test** umumiy Python to‘plamiga kiritilgan: API tez javob berishi, fon yoqish/o‘chirish, bir foydalanuvchida parallel amalni bloklash, vaqtinchalik xato va retry, server qayta ishga tushishida tiklash, birinchi profil snapshoti olinmasligi hamda scheduler/API lock almashinuvi.
- `RUN_BROWSER_SMOKE=1 python -m unittest tests.test_frontend_runtime -v`: **3/3 Chromium brauzer testi o‘tdi**, 412px mobil viewport hamda UI navigatsiya, Auto Clock toggle/spinner/polling, javobi yo‘qolgan tarmoq so‘rovi, DM va kampaniya boshqaruvlarini tekshirdi.
- Python kompilyatsiyasi, Inline JavaScript sintaksisi, v22 Auto Clock API/UI/DB kontrakti, launcher, campaign/DM va boshqa mavjud validatorlar muvaffaqiyatli.
- Qo‘llanma DOCX va PDF ga render qilindi; PDF **27 sahifa**, A4, PyMuPDF ochish/preflight va sahifa render tekshiruvlaridan o‘tdi.

## Auto Clock sinovlari qamrovi
- Server foydalanuvchi tanlovini SQLite ga tez saqlaydi; Telegram MTProto profilga yozish fon vazifasida bajariladi.
- UI `YOQILMOQDA`, `O‘CHIRILMOQDA`, `YANGILANMOQDA` holati va spinner ko‘rsatadi, 1 soniyada server statusini kuzatadi (180 soniyagacha), tugmalarni parallel bosishdan himoya qiladi.
- Server saqlagan ON holatiga javob yo‘qolsa, UI serverdan holatni qayta oladi.
- Bir uid uchun API va scheduler parallel profil yozmaydi.
- `operation_state`, `enabled` va `pending_restore` qiymatlari server qayta ishga tushganda qayta tiklanadi.
- Vaqtinchalik xatoda tanlov saqlanadi, `last_error` va `next_retry_at` yoziladi; retry 30 soniyadan boshlanadi va 900 soniyagacha oshishi yoki Telegram FloodWait muddatiga amal qilishi mumkin.
- Birinchi profil snapshot olinmagan bo‘lsa, tizim noto‘g‘ri “FAOL” demaydi va noma’lum profil ma’lumotlarini tiklashga urinmaydi.

## Jonli sinov chegarasi
Test muhitida haqiqiy Telegram foydalanuvchi akkaunti mavjud emas. MTProto `UpdateProfileRequest` va Telegram serverining real tarmoq javobi tezligi alohida akkauntda jonli tekshirilmagan. Unit testlar soxta Telethon klientidan foydalanadi; ular kodning qaror, UI holati va retry oqimini tasdiqlaydi, Telegram serveri siyosati yoki tarmoq sifatini emas.
