> Arxiv: bu v17 talablarining tarixiy nusxasi. v18 uchun amaldagi qoidalar `BOT_V18_REQUIREMENTS_UZ.md` da.

# Reklama Manager v17 — talablar va edge-case sinov rejasi

Bu hujjat yangi reliz uchun besh mustaqil yo‘nalishni belgilaydi. Har bir yo‘nalish uchun 200 tadan, jami 1000 ta kutilmagan holat va yechim CSV fayllarida berilgan. Bu sinov matritsasi; ularning barchasi avtomatik bajarilgan test degani emas. Har bir holat kodga test sifatida kiritilib, real Telegram test akkauntlari bilan alohida tekshirilishi kerak.

## A. Admin DB eksport
- Admin tugmasi DB snapshotni SQLite online backup bilan oladi.
- `integrity_check` o‘tgandan keyingina so‘rov yuborgan adminning shaxsiy bot chatiga yuboriladi.
- Vaqtinchalik fayl har qanday natijada o‘chiriladi. Eksportda shifrlangan sessiya ma’lumotlari bo‘lishi mumkin; fayl maxfiy.

## B. Broadcast
- Matn, rasm, video, animatsiya/GIF, audio, voice va hujjat + caption.
- Auditoriya snapshot: all, premium, free, connected, unconnected.
- Darhol yoki rejalashtirilgan yuborish; progress, sent/failed/skipped, cancel.
- Har bir recipient idempotent holatda; FloodWait kutish, transient retry, bloklangan foydalanuvchini skipped qilish.
- Bir media + caption yoki text-only hozirgi versiya. Album, inline tugmali post va format muharriri alohida kengaytma.

## C. Navbatsiz buyurtmalar
- Har bir kompaniya mustaqil va darhol active. `queued`, FIFO va 100 global active limit yo‘q.
- Parallel kampaniyalar uchun atomik reservation; har bir kampaniyada user unique.
- Targetga yetganda yangi join qat’iy to‘xtaydi.

## D. 72 soatsiz majburiy obuna
- 72 soatlik reminder cutoff olib tashlanadi.
- /start faol promptni qayta ko‘rsatadi; bir xil so‘rovni cheksiz yangi xabar qilib yubormaydi.
- A’zolik tasdiqlangach normal start, Auto-obuna tushuntirishi va Web App tugmasi chiqadi.
- Auto-obuna roziligi va haqiqiy Telegram membership tasdig‘i alohida. Yangi akkauntlarda default OFF; oldingi avtomatik default qiymati explicit consent deb hisoblanmaydi.

## E. Userbot orqali botni avtomatik admin qilish
- Buyurtma yaratuvchining ulangan userbot sessiyasi uning owner/admin + add_admins vakolatini tekshiradi.
- Telethon orqali RM botiga minimal zarur admin huquqi beriladi.
- Bot API get_chat_member bilan bot adminligini qayta tasdiqlaydi.
- Bot API adminlikni tasdiqlamaguncha buyurtma yaratilmaydi. Bot keyinchalik adminlikdan chiqarilsa, `my_chat_member` hodisasi buyurtmani xavfsizlik uchun to‘xtatadi va egasini ogohlantiradi. Narx/balans userbot admin o‘zgarishidan oldin tekshiriladi, pul yechish va buyurtma yozuvi esa bitta SQLite transactionda bajariladi. Admin tayinlashdan keyingi DB xatosida bot admin bo‘lib qolishi mumkin, lekin balans yechilmaydi va buyurtma active deb qaytarilmaydi; qayta urinish mavjud admin holatini qayta tekshiradi.

## F. Hozircha aniqlashtirilmagan attribution qoidasi
- Hozirgi kod buyurtma faol bo‘lgandan keyin Telegram tasdiqlagan yangi a’zolik hodisalarini hisoblaydi, shu jumladan odam guruhni mustaqil topib kirgan bo‘lsa ham. Faqat RM `/start` oqimidan kelgan a’zolarni sanash kerakmi yoki barcha haqiqiy yangi a’zolarni sanash kerakmi — bu biznes qoidasini egasi alohida tasdiqlashi kerak.
- Hozirgi buyurtma formasi ommaviy `@username` kanal/superguruhni talab qiladi; private invite-link buyurtmalari bu oqimda yo‘q.

## G. Release gate
1. Python compile va unit testlar.
2. DB migration eski DB nusxasida va bo‘sh DB da.
3. Frontend JS syntax va browser testlari.
4. Broadcast fake bot bilan 200+ recipient simulyatsiyasi, restart/resume va cancel.
5. SQLite backup parallel yozuv vaqtida integrity check.
6. Telegram test kanalida auto-admin, chat_member join/leave va bot huquqlari.
7. Termux Android start/stop, archive upgrade, `.env`, APP_MASTER_KEY, DB va Telethon sessiya saqlanishi.
8. Faqat barcha gate o‘tgandan keyin `17.0.0` final deb e’lon qilinadi.
