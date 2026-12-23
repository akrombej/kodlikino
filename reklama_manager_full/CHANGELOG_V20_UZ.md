# Reklama Manager v20.0.0 — o‘zgarishlar

## Telegram `BUTTON_URL_INVALID` tuzatishi
- `APP_URL` uchun umumiy HTTPS origin validatori qo‘shildi.
- Placeholder, HTTP, localhost, private IP, path/query/fragment mavjud manzillar Web App tugmasiga berilmaydi.
- Telegram Web App tugmasini yuborishda `BUTTON_URL_INVALID` xatosi ushlanadi; bot update’i yiqilmaydi.
- `APP_URL` sozlanmagan bo‘lsa, tugmasiz tushunarli xabar yuboriladi.
- Guruhga obuna tugmasida endi noto‘g‘ri APP_URL fallback ishlatilmaydi; public username yoki saqlangan `t.me` invite URL ishlatiladi.

## Termux Cloudflare launcher
- `bash start.sh` endi bitta ishga tushirish buyrug‘i.
- Portlar ketma-ket tanlanadi: 8080, 8090, 8190, 8290 ... jami 100 nomzod.
- Cloudflare Quick Tunnel shu tanlangan portga ulanadi.
- Tunnel bergan HTTPS URL va port `.env` ichiga avtomatik yoziladi.
- `.env` dagi boshqa maxfiy sozlamalar o‘zgartirilmaydi.
- FastAPI + Telegram bot faqat tunnel URL tayyor bo‘lgach ishga tushadi va tanlangan portdan foydalanadi.
- `/health` tekshiruvi, log fayllar va Ctrl+C bilan toza to‘xtatish qo‘shildi.

## Tekshiruv chegarasi
Launcher, URL validator va handler guard’lar lokal test qilindi. Cloudflare tarmoq ulanishi hamda Telegram’ning ayni bot tokeni uchun Web App URL qabul qilishi Termux qurilmasidagi jonli ishga tushirishda tekshiriladi.
