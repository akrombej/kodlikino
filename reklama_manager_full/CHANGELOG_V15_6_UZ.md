# Reklama Manager v15.6 — DM, majburiy guruh va obunachi buyurtmalari

## DM
- `∞` per-chat kunlik limitini haqiqiy cheksiz qiymat sifatida saqlaydi (`0` = per-chat limit yo‘q).
- `∞` tanlanganda UI va backend `every_message` rejimini birga saqlaydi; eski 5 ta per-chat limitga qayta tushmaydi.
- Tarifning umumiy kunlik kvotasi saqlanadi: boshlang‘ich qiymatlar Free 20, Trial 100, Premium 300 javob/kun; admin sozlamalari ustun.
- Brauzer smoke test `∞` tanlovi yuborgan aniq API payload va rejimni tekshiradi.

## Majburiy guruh
- Free foydalanuvchi kamida bitta faol/saqlanish davridagi buyurtma guruhiga a’zo bo‘lmaguncha botning asosiy funksiyalari ochilmaydi.
- Tekshiruv bot `/start` middleware’ida ham, Web App operatsion API’larining `current_user` tekshiruvida ham bajariladi.
- A’zolik Telegram `getChatMember` bilan tasdiqlanadi; ijobiy keshlangan tekshiruv 45 soniyadan ortiq ishlatilmaydi. Premium va adminlar bu talabdan ozod.
- Buyurtmalar, majburiy-guruh tekshiruvi, to‘lov va Premium olish sahifalari gate’dan o‘tish uchun ochiq qoladi.
- Free foydalanuvchi bir vaqtning o‘zida ko‘pi bilan 3 ta faol kampaniya guruhida hisobga olinadi.

## Obunachi buyurtmalari
- Buyurtma yaratish, buyurtmalar ro‘yxati, tekshiruv va statistika alohida sahifada; yaratish va “Buyurtmalarim” alohida oynalar.
- Bir target guruh/kanal uchun bir vaqtda faqat bitta faol/navbatdagi shartnoma ruxsat etiladi: bitta join ikki buyurtmaga ikki marta sotilmaydi.
- Bot va buyurtma egasi target guruh/kanalda administrator bo‘lishi tekshiriladi.
- Standart maksimal faol shartnomalar soni 100; 101-buyurtma navbatga olinadi va 5x narx qo‘llanadi. Admin sozlamasi 100 dan yuqoriga ko‘tara olmaydi.
- Saqlanish muddati 0 kundan farqli bo‘lsa, narxga kamida 2x qayta-to‘ldirish koeffitsiyenti qo‘llanadi (admin o‘zgartirishi mumkin).
- Maqsadga yetgan paytda retention taymeri boshlanadi. 90 kunlik misolda deadline aniq `retention_started_at + 90*86400`; a’zo chiqishi, bo‘sh joy yoki pauza bu taymerni uzaytirmaydi/qayta boshlamaydi.
- A’zo chiqsa, hisobdan chiqariladi, egaga ogohlantirish boradi, foydalanuvchiga ixtiyoriy qayta qo‘shilish xabari yuboriladi va yangi rozilik bergan qatnashchi bilan bo‘sh joy to‘ldiriladi. Bot hech kimni avtomatik qo‘shmaydi yoki qayta qo‘shmaydi.
- Deadline tugagach shartnoma `completed` bo‘ladi; yangi a’zo yig‘ish to‘xtaydi va kechikkan joinlar buyurtmani qayta ochmaydi.
- Telegram `chat_member` yangilanishlari asosiy real-time hisob manbai. Scheduler har 15 soniyada ishlaydi, ma’lum a’zolar va pending foydalanuvchilarni sozlangan interval/batch bilan qayta tekshiradi.
- Oldindan guruhda bo‘lgan a’zolar `baseline_member_count` sifatida ma’lumot uchun saqlanadi, lekin buyurtmaning yangi natijasiga sun’iy qo‘shilmaydi.

## Premium va admin aloqasi
- Premium mustaqil asosiy sahifaga chiqarildi; Profil ichida yashirilmaydi. Tarif narxi, muddat, imkoniyatlar va Free/Premium taqqoslash API’dan yuklanadi.
- Premium foydalanuvchi majburiy guruh talabidan ozod.
- Profil va promo sahifasidagi “Admin bilan yozish” haqiqiy `https://t.me/<username>` manzilini ochadi.
- Admin username avtomatik topilmasa, `.env` ichida `ADMIN_USERNAME=haqiqiy_username` sozlang.

## Ma’lumotlar
- DB o‘zgarishlari additive migratsiya; mavjud user, balans, tarix, `.env`, `APP_MASTER_KEY`, media va Telegram sessiyalarini o‘chirish talab qilinmaydi.
