> Arxiv: bu hujjat v17 relizining tarixiy tavsifi. Retention va Auto-obuna bo‘yicha amaldagi qoidalar `CHANGELOG_V18_UZ.md` da.

# Reklama Manager v17.0.0 — Admin markazi va broadcast

## Admin DB eksporti
- Admin markazida DB eksport tugmasi qo‘shildi.
- SQLite online backup API ishlatiladi; WAL rejimidagi faol bazani oddiy fayl nusxalash orqali buzib olish xavfi kamaytiriladi.
- Eksport faqat so‘rov yuborgan adminning botdagi shaxsiy chatiga yuboriladi.
- Vaqtinchalik snapshot yuborilgach o‘chiriladi; serverning `data/backups` katalogida doimiy saqlanmaydi.
- SQLite `integrity_check` tekshiruvi mavjud.

## Broadcast
- Auditoriya: barcha, Premium, Free, akkaunti ulangan, akkaunti ulanmagan foydalanuvchilar.
- Xabar: matn, rasm, video, animatsiya/GIF, audio, voice yoki hujjat; media bilan caption ishlaydi.
- Rejalashtirilgan yuborish va darhol yuborish qo‘llanadi.
- Har bir qabul qiluvchi alohida status bilan saqlanadi; worker restartdan keyin pending oluvchilardan davom etadi.
- FloodWait, bloklangan bot, noto‘g‘ri media va vaqtinchalik xatolar alohida qayd qilinadi.
- Admin yuborish jarayonini bekor qilishi mumkin; allaqachon yuborilgan xabarlar qaytarib olinmaydi. Yakunlangan ishda aniq `failed` qabul qiluvchilarni qayta yuborish mumkin; noaniq `unknown` holatlar dublikat xavfi sabab qayta yuborilmaydi.

## Muhim cheklov
Bu relizda broadcast bitta media fayl + caption yoki matnli xabarni yuboradi. Bir nechta fayldan iborat media-albom, tugmali postlar va HTML/Markdown format muharriri keyingi bosqich uchun alohida talab sifatida qoladi; ularni bor deb ko‘rsatmaymiz.

## Obunachi buyurtmalari — yangi biznes qoidalari
- `queued`/FIFO buyurtmalar navbati olib tashlandi; barcha yangi buyurtmalar darhol `active` bo‘ladi.
- Global 100 ta faol buyurtma limiti va 5x overflow narxlash bekor qilindi.
- 72 soatlik takroriy obuna xabari cheklovi olib tashlandi. `/start` mavjud faol promptni qayta ko‘rsatadi.
- Bir foydalanuvchi uchun uchta kampaniya chegarasi olib tashlandi; oldingi buyurtmada qatnashgan foydalanuvchi boshqa yangi buyurtmaga ham jalb qilinishi mumkin.
- Maqsadga birinchi marta yetilgach, yangi odam yig‘ish qat’iy to‘xtaydi. Tanlangan retention muddati faqat a’zolikni kuzatadi; bo‘shagan joy qayta to‘ldirilmaydi.
- Auto-obuna yoqilganining o‘zi gate'dan ozod qilmaydi. Userbot join qiladi, keyin Bot API a’zolikni tasdiqlagandan keyingina natija qayd qilinadi.
- Auto-obuna uchun join so‘rovidan oldin atomik joy band qilinadi; xatoda band joy bo‘shatiladi.
- Yangi buyurtma yaratishda ulangan egasining userbot sessiyasi `add_admins`/creator vakolatini tekshiradi va RM botini avtomatik admin qiladi. Bot API orqali adminlik tasdiqlanmaguncha buyurtma faol deb qaytarilmaydi. `my_chat_member` hodisasi bot adminlikdan chiqarilganini kuzatadi va buyurtmani xavfsizlik uchun `error` holatiga o‘tkazadi; huquq qaytgach egasi «Davom ettirish»ni bosadi.

## Broadcast xavfsizligi
- Qabul qiluvchi ro‘yxati job yaratilgan paytda snapshot qilinadi.
- Har bir qabul qiluvchi atomik `pending → sending` lease bilan band qilinadi; ko‘p worker bir xil userga ikki marta yubormaydi.
- Server uzilib, Telegram qabul qilgan-qilmagani noma’lum bo‘lsa, expired sending `unknown` deb belgilanadi va takroriy yuborilmaydi.
- Admin Telegram shaxsiy chatiga preview yuborishi mumkin; auditoriya soni oldindan ko‘rsatiladi.
