# Reklama Manager v15.9 — QR login va login dizayni

## Yangi imkoniyatlar
- Telegram akkauntni QR kod orqali ulash qo‘shildi; telefon raqami orqali login zaxira usul sifatida saqlandi.
- QR kodi Telethon `qr_login()` oqimidan olinadi va serverda lokal SVG sifatida chiziladi. QR token tashqi QR servisiga yuborilmaydi.
- QR holati ticket orqali tekshiriladi; token javoblari `no-store` bilan qaytariladi.
- QR muddati tugaganda yangilash, QR loginni bekor qilish va telefon loginiga o‘tish qo‘shildi.
- QR orqali kirishda Telegram 2FA yoqilgan bo‘lsa parol bosqichiga, keyin esa mavjud PIN shifrlash bosqichiga o‘tiladi.
- Telefon-kod, qayta yuborish, 2FA va PIN oqimi saqlab qolindi.

## Login UI
- Login oynasi mobil qurilmalar uchun qayta dizayn qilindi: bosqich ko‘rsatkichi, QR/telefon tablari, QR taymer, yangilash va xavfsizlik ko‘rsatmalari.
- `[hidden]` atributining CSS tomonidan bekor bo‘lishi tuzatildi: yuklanish qatlami QR ustida qolmaydi, 2FA/PIN bosqichida usul tanlash yashiriladi.
- QR dan telefon loginiga o‘tilganda eski QR vazifasi serverda to‘xtatiladi; avtorizatsiya allaqachon bajarilgan bo‘lsa, vaqtinchalik sessiya logout qilinadi.
- QR yangilash server tomonda ham expiry vaqtini tekshiradi; brauzerning oxirgi polling so‘roviga bog‘liq emas.

## Xavfsizlik va ma’lumot
- QR status/start/refresh/cancel endpointlari faqat amaldagi login ticket egasiga xizmat qiladi.
- QR javoblari cache qilinmaydi; ticket va token URL query yoki tashqi QR xizmatiga yuborilmaydi.
- Mavjud `.env`, `APP_MASTER_KEY`, SQLite baza, `data/`, media va Telethon sessiyalari release ZIP ichiga kiritilmagan.
