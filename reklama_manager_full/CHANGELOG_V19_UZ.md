# Reklama Manager v19.0.0 — o‘zgarishlar

## Auto-obuna va avtomatik qayta tiklash
- Yangi foydalanuvchi uchun Auto-obuna standart yoqilgan; oldindan ongli ravishda `OFF` tanlagan foydalanuvchining tanlovi migratsiyada saqlanadi.
- Kampaniya guruhidan chiqqan, Auto-obunasi yoqilgan va Telegram userbot akkaunti ulangan a’zo uchun bot Telethon `JoinChannelRequest` orqali haqiqiy qayta qo‘shilishni bajaradi.
- Bot API qayta a’zolikni tasdiqlamaguncha buyurtma hisoblagichi oshirilmaydi.
- Auto-obuna o‘chirilgan bo‘lsa, userbot qo‘shilish so‘rovini yubormaydi; guruhga qo‘lda kirish uchun havola va sozlamani o‘chirish/yoqish tugmasi qoladi.
- Bo‘shagan joy retention muddati ichida boshqa foydalanuvchi bilan to‘ldiriladi; avvalgi tugash vaqti yangidan boshlanmaydi.
- FloodWait, akkaunt sessiyasi, yopiq guruh va ban xatolari alohida yoziladi. Vaqtinchalik xato Auto-obunani avtomatik o‘chirmaydi. Foydalanuvchi o‘zi qayta yoqqanda bloklangan qayta urinish holati tozalanadi.
- `chat_member` hodisasi kelganda navbat shu zahoti ishga tushadi; doimiy scheduler ham yo‘qolib qolgan hodisalarni tuzatish uchun qoladi.
- Web App ochilishi bilan majburiy a’zolik tekshiriladi va bloklangan darvoza darhol ko‘rsatiladi. Operatsion API’lar server tomonida ham darvoza bilan himoyalangan.

## Web App interfeysi
- Premium imkoniyatlarining sarlavha va tavsiflari alohida bloklarga ajratildi; mobil kartalarda matn bir-biriga yopishmaydi.
- Buyurtma narxi, izoh, forma maydonlari va tasdiqlash tugmalari vertikal, o‘qilishi oson tartibga keltirildi.
- Tor ekranlarda buyurtma tugmalari bitta ustunga tushadi.

## 1,000 ta bajariladigan siyosat holati
- `reports/V19_AUTO_SUB_POLICY_1000_CASES.csv` 1,000 ta takrorlanmaydigan policy kirish kombinatsiyasini o‘z ichiga oladi (qaror funksiyasining parametrlari bo‘yicha).
- `tests/test_v19_policy_1000.py` CSV’dagi barcha holatlarni production `auto_subscribe_policy()` funksiyasi orqali bajaradi va kutilgan qaror bilan solishtiradi.
- Qo‘shimcha integratsion testlar Telethon `JoinChannelRequest` chaqirilishini, Bot API tasdig‘ini, Auto OFF holatida userbot chaqirilmasligini va FloodWait’da Auto ON saqlanishini tekshiradi.

## Tekshiruv chegarasi
Avtomatlashtirilgan testlar test muhitidagi soxta Telegram klienti va Bot API javoblaridan foydalanadi. Bu haqiqiy Telegram serveriga ulanish sinovi emas. Jonli qayta qo‘shilishni tasdiqlash uchun Termux/Railway serverida haqiqiy bot tokeni, API_ID/API_HASH va ulangan userbot sessiyasi bilan sinash zarur.
