# DM Auto Javob — v14 ishlash arxitekturasi

## 1. Transport

Shaxsiy DM va guruh reply foydalanuvchi Profil orqali ulagan Telegram akkauntidan Telethon/MTProto orqali yuboriladi. Telegram Business/Chat Automation oqimi ishlatilmaydi. Bot API faqat boshqaruv botining o‘z xabarlari va Web App kirishida ishlaydi; user DM javobini yubormaydi.

## 2. Kiruvchi private DM oqimi

1. `PersonalDMUserbotSupervisor` ulangan akkaunt clientiga `NewMessage(incoming=True)` listener biriktiradi.
2. Event private chat ekanligi, akkaunt egasi, sender, message id va bot/o‘z xabari filtrlari tekshiriladi.
3. Suhbat holati `operator`, `excluded`, manual pause va vaqtinchalik pause bo‘yicha tekshiriladi.
4. Javob matni ustuvorligi:
   - foydalanuvchi yaratgan mos maxsus keyword qoidasi;
   - 200 ta built-in greeting kalit so‘zlari (faqat switch yoqilgan bo‘lsa);
   - ish jadvali yoqilgan bo‘lsa ish vaqti / ish vaqtidan tashqari javobi;
   - custom catch-all qoida;
   - standart `personal_text` fallback.
5. Reja/tarif, global kunlik quota va per-chat quota tekshiriladi. `BEGIN IMMEDIATE` ichida dedupe, quota reserve va outbox insert atomik bajariladi.
6. Worker navbatni atomik `queued → sending` claim qiladi. Yuborishdan oldin akkaunt, switch, chat pause va umumiy cooldown qayta tekshiriladi.
7. `client.send_message()` aynan ulangan Telethon klienti orqali ishlaydi. Reply-to switch yoqilgan bo‘lsagina source message ID beriladi.
8. Muvaffaqiyat `sent`; aniq rad etish `failed`; oldindan yuborilmagan item bekor qilinsa `cancelled`; natija noaniq bo‘lsa `unknown`.

## 3. Guruh reply oqimi

1. `GroupReplySupervisor` listeneri faqat guruh/superguruh xabarlarini tekshiradi.
2. Javob faqat ulangan akkauntning o‘z xabariga reply bo‘lsa qabul qilinadi; bot, o‘z xabari, kanal va boshqa xabarlarga javob berilmaydi.
3. Reply event ichida kutib yuborilmaydi. Xabar, chat/message ID, original reply ID, yuborish matni, delay va quota reservation `dm_group_processed_messages` jadvaliga yoziladi.
4. `group_outbox_worker` navbatni yuboradi. Server qayta ishga tushganda queued itemlar tiklanadi; sending natijasi noaniq bo‘lsa unknown qilinib, dublikat yuborilmaydi. Private va group itemlarda 180 soniyalik lease bor; kutilmagan worker to‘xtashi natijasida lease eskirsa, recovery uni unknown qiladi va quota’ni qaytarmaydi.

## 4. Quota siyosati

- Kunlik chegaralar `personal_timezone` bo‘yicha hisoblanadi.
- Private va group uchun umumiy kunlik kvotalar alohida hisoblanadi; private uchun har bir chatning tarif limiti ham qo‘llanadi.
- Queue yaratilganda quota band qilinadi.
- Telegram aniq yuborishni rad etsa yoki hali yuborilmagan queued item bekor qilinsa quota bir marta qaytariladi.
- `sent` quota sarflangan hisoblanadi.
- `unknown` quota sarflangan hisoblanadi: ehtimoliy yuborilgan xabar uchun qayta quota berish dublikat yuborishga olib kelishi mumkin.
- Bir xil update unique key bilan bir marta qabul qilinadi.

## 5. Telegram kutishlari va xatolar

- `FloodWait`/`SlowModeWait` soniyasi to‘liq saqlanadi; qiymat 3600 soniya bilan kesilmaydi.
- Private va group worker akkaunt darajasidagi `send_cooldown_until`ni hurmat qiladi.
- Tarmoq timeout yoki connection uzilishi yuborish natijasini noaniq qilsa, item `unknown` bo‘ladi va avtomatik qayta yuborilmaydi.
- Aniq `USER_IS_BLOCKED`, peer invalid, write forbidden yoki akkaunt ruxsati xatosi `failed` holatiga o‘tadi va quota qaytariladi.
- Private/group outbox worker hamda userbot/group listener supervisor tasklari kutilmagan xatodan so‘ng `resilient_worker` nazoratchisi ostida qayta ishga tushadi.

## 6. Operator va user controls

- Chat bo‘yicha `active`, `paused`, `operator`, `excluded` va manual pause holatlari avvalgi funksiyalar bilan saqlangan.
- Operator qo‘lda javob berganda faqat shu chatdagi yuborilmagan queued avtomatik javoblar bekor qilinadi.
- Sending/unknown xabarni kuch bilan bekor qilish yoki qayta yuborish orqali dublikat xavfi yaratilmaydi.
- Personal/group switch, reply-to, delay, default text, custom rules, greetings, schedule va Free/Trial/Premium limitlar saqlangan.

## 7. DB va restart

Migrations additive: yangi ustunlar qo‘shiladi, foydalanuvchi, accounts, shifrlangan session va mavjud DM sozlamalari o‘chirilmaydi. Startupda qolgan `sending` item natijasi noma’lum deb belgilanadi. Eski DB ustunlari va ma’lumotlar migratsiya qilinadi; `APP_MASTER_KEY` almashtirilmaydi.

## 8. 500 hodisa ssenariysi

`reports/DM_500_SENARIY.csv` 25 ta toifa × 20 ta alohida event = 500 ta vaziyatni qamrab oladi. Har bir qatorda old shart, kutiladigan qaror, state, tiklash harakati, ehtimollik bahosi, xavf va kod sohasi bor. Bu ishga tushiriladigan 500 ta branch emas; DM yuborishdagi edge-case va operatsion vaziyatlarning QA reyestri.

## 9. Real sinov chegarasi

Lokal testlar Telethon client mocki bilan navbat, qaror, xato va DB tranzaksiyalarni sinaydi. Bu Telegram serverida jonli yuborish, real hisobning spam cheklovlari yoki haqiqiy FloodWaitni laboratoriya darajasida tasdiqlamaydi. Release oldidan o‘z test akkauntingda bitta private test chat va bitta test guruhda qo‘lda sinov kerak.
