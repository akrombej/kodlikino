# Obunachi kampaniyasi v13 — `/start` obuna darvozasi

## Maqsad

Kampaniya yaratilganda bot maxsus invite/referral havolasi yaratmaydi. Bitta tanlangan ochiq kanal/guruh botning global `/start` obuna darvozasiga aylanadi.

## Ishlash tartibi

1. Kampaniya egasi ochiq `@username` yoki `https://t.me/username` kiritadi.
2. Bot tanlangan chatga kira olishini va o‘zi administratorligini tekshiradi.
3. Kampaniya yaratuvchi Telegram foydalanuvchining o‘zi ham shu chatda administrator/creator bo‘lishi tekshiriladi.
4. Kampaniya yaratiladi va `subscriber_start_gate_campaign_id` sozlamasiga yoziladi.
5. Yangi foydalanuvchi botga `/start` yuboradi. Bot `getChatMember` orqali uning a’zoligini tekshiradi.
6. A’zo bo‘lmasa `https://t.me/<username>` manziliga o‘tish tugmasi va `Obunani tekshirish` callback tugmasi chiqadi. Pending yozuv yaratiladi.
7. Foydalanuvchi o‘zi a’zo bo‘lgach callback tugmasini bosadi. Bot a’zolikni qayta tekshiradi. Pending yozuvi bo‘lsa, yangi a’zolik statistikaga qo‘shiladi.
8. A’zo allaqachon mavjud bo‘lsa, bot yana obuna bo‘lishni so‘ramaydi; foydalanuvchiga oldindan a’zo ekanini aytadi va panelga yo‘l beradi. Oldingi mavjud a’zolar kampaniya maqsadiga yangi a’zo sifatida qo‘shilmaydi.
9. `/Boshqaruv paneli` ham a’zolikni qayta tekshiradi; Web App deep linkini bot orqali olishdan avval ham darvoza qo‘llanadi.

## Havola haqida

- Yangi alohida `createChatInviteLink` havolasi yaratilmaydi.
- UI’da ulashish/nusxalash kampaniya tugmalari mavjud emas.
- Faqat foydalanuvchining o‘zi kiritgan ochiq Telegram chatining mavjud `t.me/username` manzili obuna bo‘lish manzili sifatida ishlatiladi.
- v8–v12 dan qolgan eskirgan invite havolalari kampaniya yaratishda bekor qilinadi. Bu tarixiy linklarni qayta tarqatmaslik uchun; yangi link generatsiyasi emas.

## Telegram huquqlari

Bot tanlangan chatda administrator bo‘lishi kerak. Kampaniya egasi ham administrator/creator bo‘lishi kerak. `Invite Users` huquqi talab qilinmaydi. `getChatMember` boshqa foydalanuvchilar haqida ishonchli ma’lumot berishi uchun Bot API bot administrator bo‘lishini talab qiladi.

## Global cheklov

Botda bir vaqtda bitta global `/start` darvozasi bor. Shu sababli yangi kampaniya o‘sha egasining oldingi faol kampaniyasini pauzaga qo‘yadi. Boshqa egaga tegishli gate jim almashtirilmaydi va API 409 qaytaradi.

## Statistik hisob

Faqat bot tomonidan obuna so‘ralgan (pending) va keyinchalik `getChatMember` bilan a’zoligi tasdiqlangan foydalanuvchi hisobga qo‘shiladi. Mavjud a’zolar, pending yozuvi bo‘lmagan callback va a’zoligi tasdiqlanmagan holat hisobga qo‘shilmaydi. Chiqib ketish a’zolik eventidan kuzatiladi; bot foydalanuvchini majburan qaytarmaydi.

## Target va saqlanish

Maqsadga yetganda `retention_days=0` bo‘lsa kampaniya tugaydi va darvoza talab qilmaydi. Saqlanish muddati tanlangan bo‘lsa, maqsad to‘liq bo‘lib turgan paytda retention hisoblanadi; a’zolar soni kamayganda hisoblagich qayta boshlanadi. Target bajarilgandan keyin darvoza faol bo‘lish/bo‘lmasligi kampaniya holatiga bog‘liq.

## Nosozliklarni tekshirish

Web App → Obunachi ko‘paytirish → kampaniya kartasi → `Obuna talabini tekshirish`:
- Bot administratorligini;
- kampaniya egasi administratorligini;
- campaign status va `is_start_gate` holatini ko‘rsatadi.

Agar ikkinchi akkaunt allaqachon target chatga a’zo bo‘lsa, `/start` obuna oynasini ko‘rsatmaydi. Real tekshiruv uchun target chatga hali kirmagan boshqa akkauntdan `/start` yuborish kerak.
