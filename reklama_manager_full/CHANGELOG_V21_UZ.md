# Reklama Manager v21.0.0 — Auto-obuna haqiqiy qayta qo‘shilish tuzatishi

## Asosiy sabab va tuzatish
- v20’da Bot API tekshiruvining o‘zi (profil Telegram ID bo‘yicha) yoki `UserAlreadyParticipantError` oqimidan keyingi Bot API javobi yetarlicha qat’iy deb qabul qilinishi mumkin edi. Ulangan Telethon sessiyasining aynan o‘sha akkaunt ekanligi va aynan o‘sha sessiya guruh a’zosi ekani mustaqil tekshirilmagan.
- Endi `accounts.tg_user_id`, `client.get_me().id` va Reklama Manager profilining `telegram_id` qiymatlari teng bo‘lishi shart. Mos kelmasa `AccountIdentityMismatch` xatosi yoziladi va qo‘shish/ muvaffaqiyat xabari bekor qilinadi.
- `client.get_peer_id(entity)` bilan yechilgan Telegram guruh ID buyurtmadagi `chat_id` bilan aynan teng bo‘lishi shart.
- Guruhdagi a’zolik Telethon `client.get_permissions(entity, 'me')` hamda Bot API `get_chat_member(chat_id, uid)` orqali tasdiqlanadi. Ikki javob mos kelmasa, hisoblagichga a’zo yozilmaydi va muvaffaqiyat xabari yuborilmaydi.
- `JoinChannelRequest` muvaffaqiyatli qaytishi, `UserAlreadyParticipantError`, yoki Bot API’ning yakka `member` javobi alohida holda muvaffaqiyat emas.
- Telegram API natijasi kechikishi mumkinligi uchun qo‘shilishdan keyin ikkala tekshiruv uch martagacha qayta bajariladi.
- Botga yuboriladigan matn faqat qo‘shilish amali haqiqatan bajarilgan bo‘lsa “qayta qo‘shildingiz” deydi. Oldindan a’zo bo‘lgan bo‘lsa “a’zolik tasdiqlandi, qayta qo‘shish talab qilinmadi” deb yozadi.
- Ulangan Telegram sessiyasi yangilanganda eski ClientPool klienti yopiladi; muvaffaqiyatsiz qayta qo‘shilish retry holati qayta ochiladi.
- Botdagi xato xabari akkaunt ID mos kelmasligi, guruh ID mos kelmasligi, MTProto/Bot API nomuvofiqligi va FloodWait holatlarini alohida tushuntiradi.

## Saqlanadigan qoidalar
- Auto-obuna standart `ON` bo‘lib qoladi.
- Foydalanuvchi `OFF` qilganida Telethon join so‘rovi umuman yuborilmaydi.
- Xato paytida Auto-obuna roziligi o‘chirib yuborilmaydi.
- Bo‘sh joyni boshqa mos foydalanuvchi bilan to‘ldirish navbati saqlanadi.
- Muvaffaqiyatsiz holatlarda `subscriber_campaign_members.is_active` va buyurtma hisoblagichi sun’iy ravishda oshirilmaydi.
