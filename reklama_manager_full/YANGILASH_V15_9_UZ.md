# v15.9 yangilash qo‘llanmasi

1. Serverni `Ctrl+C` bilan to‘xtating.
2. Mavjud `.env`, SQLite baza (shu jumladan `-wal`/`-shm`), `data/`, media va Telethon sessiyalarining zaxira nusxasini oling.
3. ZIP arxivini loyihaning ota katalogiga oching. Arxiv ichida `reklama_manager_full/` katalogi bor.
4. Mavjud `.env` faylni saqlang; yangi `.env.example` bilan almashtirmang.
5. `APP_MASTER_KEY`ni o‘zgartirmang. Baza yoki Telethon sessiyalarini o‘chirmang.
6. Faol virtual muhitda `python -m pip install -r requirements.txt` bajaring. `qrcode==8.2` QR tasvirini lokal SVG ko‘rinishida yaratish uchun kerak.
7. `bash scripts_validate.sh` bilan testlarni ishga tushiring.
8. `bash start.sh` bilan serverni qayta ishga tushiring.
9. Telegram botdan Profil → Telegram akkaunt → Ulanish havolasini oching. Avval QR kod ko‘rinadi; Telegram ilovasida Sozlamalar → Qurilmalar → Qurilmani ulash orqali skaner qiling.
10. Telegram 2FA yoqilgan bo‘lsa, login sahifasida 2FA parolini kiriting. So‘ng kamida 8 belgili lokal PIN yarating.
11. QR ishlamasa, “Telefon raqami” tabiga o‘tib, avvalgi telefon-kod usulidan foydalaning.

## Ma’lumotlarni saqlash

Yangilanish ZIPida `.env`, `APP_MASTER_KEY`, SQLite baza, `data/`, media yoki Telegram sessiyalari yo‘q. Ularni qo‘lda o‘chirmang yoki almashtirmang. QR login ham yakunda mavjud shifrlangan session saqlash yo‘lidan foydalanadi.

## Jonli tekshiruv chegarasi

Lokal browser sinovlari API mock bilan bajariladi. Haqiqiy Telegram QR skaneri, real Telegram 2FA va Termux/Android Telegram WebView'da jonli auth sinovi serverdagi haqiqiy `TG_API_ID`/`TG_API_HASH` va alohida test akkaunt bilan bajarilishi kerak.
