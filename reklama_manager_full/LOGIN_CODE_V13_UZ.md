# Telegram login kodi v13

## Telefon formati

Telefon serverga E.164 formatida yuboriladi: `+` va mamlakat kodi bilan 7–15 raqam. Misollar: `+12025550123` (AQSh), `+998901234567` (O‘zbekiston). Tanlagich yuklanmasa, to‘liq xalqaro formatni qo‘lda kiritish yo‘li mavjud.

## Kod yuborish

Telethon `send_code_request` (Telegram `auth.sendCode`) ishlatiladi. Javobdan kodning haqiqiy turi (`SentCodeTypeApp`, SMS, email, Firebase va h.k.), `next_type` va server bergan timeout olinadi. Interfeys aynan shu usulni ko‘rsatadi.

## Qayta yuborish

Qayta yuborish server bergan timeout tugagandan so‘ng `auth.resendCode` orqali bajariladi. `phone_code_hash` yangilanadi. Qayta yuborish urinishlari soni chegaralangan. Flood va Telegram cheklovlari uchun server `seconds` qiymati bilan xabar qaytaradi.

## Muhim cheklov

Ilova barcha mamlakatlarda, barcha operatorlarda yoki barcha raqamlarda SMS yetkazilishini kafolatlay olmaydi. Telegram kodni mavjud kirilgan Telegram qurilmasiga, SMS, email yoki boshqa yo‘lga yuborishni o‘zi tanlaydi. Ba’zi Firebase SMS oqimlari rasmiy Telegram mobil ilovasiga xos; uchinchi tomon MTProto ilovasi buni majburlay olmaydi. `PhoneNumberBanned`, `PhoneNumberFlood`, `SendCodeUnavailable`, noto‘g‘ri API ID va shunga o‘xshash xatolar aylanib o‘tilmaydi.

Bu ilova Telegramning xavfsizlik/anti-spam mexanizmlarini chetlab o‘tmaydi, qo‘shimcha tasdiqlash uchun avtomatik to‘lov qilmaydi va SMS xizmatini o‘zi taqdim etmaydi.
