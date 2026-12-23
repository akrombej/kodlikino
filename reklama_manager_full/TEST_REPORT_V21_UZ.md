# v21.0.0 tekshiruv hisoboti

## Test natijalari
- `bash scripts_validate.sh`: **193 ta test muvaffaqiyatli**, 7 ta brauzer testi umumiy rejimda ixtiyoriy skip.
- `RUN_BROWSER_SMOKE=1 python -m unittest tests.test_frontend_runtime tests.test_login_qr_browser -v`: **7/7 brauzer testi muvaffaqiyatli**.
- Python kompilyatsiyasi va barcha mavjud statik validatorlar: OK.

## Auto-obuna uchun yangi regressiyalar
- Bot API `member` deb, Telethon sessiyasi esa `not member` deb javob berganda muvaffaqiyat xabari yuborilmaydi va DB’da `is_active=0` qoladi.
- Ulangan sessiyaning `get_me().id` qiymati Reklama Manager profil ID’siga teng bo‘lmasa `JoinChannelRequest` chaqirilmaydi.
- Bot API va MTProto’ning ikki tekshiruvi mos kelganidagina qayta qo‘shilish qayd qilinadi.
- `JoinChannelRequest` muvaffaqiyatli qaytsa-yu, keyingi MTProto tekshiruvi a’zolikni tasdiqlamasa, bot “qayta qo‘shildi” demaydi.
- Guruh username’i boshqa chatga yechilsa, `get_peer_id()` nomuvofiqlikni aniqlaydi va qo‘shilishni to‘xtatadi.
- `UserAlreadyParticipantError` alohida muvaffaqiyat sifatida qabul qilinmaydi.
- FloodWait’da Auto `ON` qoladi va qayta urinish vaqti saqlanadi.

## Muhim cheklov
Ushbu muhitda Telegram’ga haqiqiy telefon sessiyasi va bot token bilan jonli qo‘shilish bajarilmadi. Telethon va Bot API javoblari integratsion testlarda nazoratli mock bilan modellashtirilgan. Jonli natija Termux’da ishga tushirilgandan keyin nazorat qilinadigan test guruhida tekshirilishi kerak. Telethon `get_me`, `get_peer_id` va `get_permissions` metodlari amaldagi Telethon hujjatlaridagi foydalanish shartlariga mos ravishda chaqiriladi: https://docs.telethon.dev/en/stable/modules/client.html
