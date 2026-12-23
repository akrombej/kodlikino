# Reklama Manager v22.0.0 - Auto Clock bir bosishda boshqarish

## Asosiy maqsad
Auto Clock yoqish/o‘chirish tugmasi endi Telegram profiliga MTProto orqali yozish jarayoni tugaguncha HTTP so‘rovini ushlab turmaydi. Tanlov birinchi navbatda bazaga saqlanadi, Telegram profilidagi o‘zgarish esa fon vazifasida bajariladi.

## UI va boshqaruv
- Tugma bosilgach darhol kutish animatsiyasi va aniq `YOQILMOQDA`, `O‘CHIRILMOQDA`, `YANGILANMOQDA` holati ko‘rsatiladi.
- So‘rov bajarilayotgan vaqtda toggle va sozlamalar takroriy bosishdan himoyalanadi.
- Web App har soniyada serverdagi haqiqiy holatni so‘rab turadi. Kuzatuv 180 soniyagacha davom etadi; keyin ham serverdan yakuniy holat qayta olinadi.
- HTTP javobi yo‘qolsa, UI checkboxni taxmin bilan qaytarmaydi: serverda saqlangan holat qayta olinadi.
- Accessibility uchun `role=status` va `aria-live=polite`; harakatni kamaytirish sozlamasida spinner tezligi pasayadi.

## Backend
- `PUT /api/auto-clock` endi `getMe` tarmoq chaqiruvini kutmaydi. Bot username keshi bo‘lmasa, fon vazifasi 15 soniyagacha aniqlashga urinadi.
- Har foydalanuvchiga bitta fon vazifasi va bitta asyncio lock: API tugmasi va daqiqalik scheduler bir vaqtda profil yozmaydi.
- `operation_state` bazada saqlanadi; server qayta ishga tushganda `enabling`, `updating`, `disabling`, `pending_restore` holatlari tiklanadi.
- MTProto client, profilni o‘qish va yozish amallari timeout bilan himoyalangan.
- Vaqtinchalik tarmoq/Telegram xatosida foydalanuvchining ON tanlovi saqlanadi, xato matni va navbatdagi retry vaqti yoziladi; retry 30 soniyadan boshlanib 900 soniyagacha oshadi yoki Telegram FloodWait muddatiga amal qiladi.
- Birinchi yoqish profil snapshotini ololmasa, UI `YOQISH QAYTA URINADI` ko‘rsatadi. O‘chirish birinchi snapshot bo‘lmagan holatda noma’lum profilni tiklashga urinmaydi.
- Akkaunt almashtirilgan yoki ID mos kelmagan holatda eski profil ma’lumotlari boshqa akkauntga yozilmaydi.

## Qo‘shimcha regressiya himoyasi
- Server saqlagan ON holati va yo‘qolgan HTTP javobi ssenariysi brauzer testiga qo‘shildi.
- Auto Clock endpoint, scheduler, database migration, spinner, polling va tiklash kontraktlari `scripts_validate.sh` bilan tekshiriladi.
- `.env.example` qo‘shildi; unda maxfiy qiymatlar yo‘q.

## Ataylab o‘zgarmagan xatti-harakatlar
- Vaqt Telegram profilining familiya qismiga qo‘shiladi va har daqiqada yangilanadi.
- @username va avatar o‘zgartirilmaydi.
- O‘chirilganda saqlangan asl ism, familiya va bio tiklanadi; foydalanuvchining qo‘lda qilgan o‘zgarishlari imkon qadar saqlanadi.
- Free tarif bio atributsiyasini saqlaydi; Premium avvalgi bio matnini o‘zgartirmaydi.
