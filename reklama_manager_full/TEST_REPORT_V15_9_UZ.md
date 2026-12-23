# Reklama Manager v15.9 — test hisoboti

## Asosiy tekshiruvlar
- `bash scripts_validate.sh`: exit 0.
- Python compileall: PASS.
- Inline JavaScript (`node --check`) — `index.html` va `connect.html`: PASS.
- Standart unittest discovery: 143 test topildi; 136 test PASS, 7 optional real-browser test standart rejimda SKIP (browser testlar alohida yoqiladi).
- Strukturaviy guard'lar: Web App navigatsiyasi, mustaqil kampaniya oynasi, Premium, majburiy guruh, kampaniya lifecycle, MTProto DM, 500 DM senariy katalogi va startup sozlamalari: PASS.

## Alohida Chromium sinovlari
Buyruq: `RUN_BROWSER_SMOKE=1 python -m unittest tests.test_frontend_runtime tests.test_login_qr_browser -v`

- 7/7 browser test PASS.
- QR login: QR rasm ko‘rinishi, polling, PIN bosqichi va login yakunlanishi.
- QR + 2FA: Telegram 2FA paroli, PIN va login yakunlanishi.
- QR expiry/refresh: eskirgan kodni yangi kodga almashtirish.
- QR → telefon usuliga o‘tish: avvalgi QR sessiyasini serverda bekor qilish.
- Telefon login fallback: kod, qayta yuborish, 2FA va PIN oqimi.
- Login UI ekran o‘lchamlari: 320, 360, 390, 430 va 768 px viewportlarda gorizontal overflow yo‘q.
- QR yuklanish qatlami tasvir tayyor bo‘lganda yashirilishi va PIN/2FA sahifasida login usuli tablari yashirilishi.

## QR tasvir
- `qrcode==8.2` bilan Telegram `tg://login?token=...` URI lokal SVG/data URI'ga o‘girildi.
- QR preview Chromium'da tasvir sifatida ko‘rindi; loading overlay ustida qolmadi.
- Tashqi QR servis ishlatilmaydi.

## Jonli Telegram sinovi — bajarilmagan
Chromium testlari API mock bilan bajarilgan. Haqiqiy Telegram QR skaneri, Telegram DC auth import, Telegram 2FA va Android/Termux'da jonli session yakunlash bu build muhitida bajarilmadi. Buni faqat foydalanuvchi o‘zining Telegram API sozlamalari va alohida test akkaunti bilan tekshirishi mumkin.
