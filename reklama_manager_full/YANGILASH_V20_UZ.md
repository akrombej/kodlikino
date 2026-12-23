# v20 ga yangilash

1. Avval mavjud `.env`, `data/` va Telethon sessiyalarini zaxiralang.
2. v20 arxivini loyiha joylashgan papkaga oching. Eski `.env` va `data/` zaxirasini saqlab, yangi loyiha fayllarini joylashtiring.
3. Kerak bo‘lsa kutubxonalarni bir marta yangilang:

```bash
python -m pip install -r requirements.txt
```

4. Termux’da loyiha papkasidan faqat bitta buyruq bering:

```bash
bash start.sh
```

Launcher avval `cloudflared` mavjudligini tekshiradi, bo‘sh port tanlaydi, quick tunnel HTTPS URL yaratadi, `.env` ga `APP_URL`/`PORT` ni yozadi va so‘ng bot hamda web serverni shu portda ishga tushiradi.

Agar `cloudflared topilmadi` desa, dastur Termux’da bir marta o‘rnatilmagan. Uni o‘rnating; keyingi ishga tushirishlarda qo‘lda tunnel ochish yoki `.env` ga URL ko‘chirish shart emas.

Server va tunnelni birga to‘xtatish uchun shu oynada `Ctrl+C` bosing. Loglar `data/runtime/server.log` va `data/runtime/cloudflared.log` ichida saqlanadi.
