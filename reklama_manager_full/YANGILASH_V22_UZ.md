# Reklama Manager v22.0.0 - Yangilash

## Yangilashdan oldin
1. Amaldagi bot/serverni `Ctrl+C` bilan to‘xtating.
2. Eski loyiha ichidan `.env` va `data/` papkasini xavfsiz joyga nusxalang. `APP_MASTER_KEY` aynan saqlansin.
3. Telethon sessiyalari SQLite bazasida shifrlangan holda saqlanadi; `data/` bazasini yo‘qotmang.

## Arxivni ochish
```bash
unzip -o /storage/emulated/0/Download/Reklama_Manager_v22.zip -d /storage/emulated/0/yanami
cd /storage/emulated/0/yanami/reklama_manager_full
```

Agar arxiv `.env.example` ni o‘z ichiga olsa ham, eski haqiqiy `.env` faylingizni ustidan yozmang. Eski `data/` papkangizni saqlang. Birinchi marta o‘rnatayotgan bo‘lsangiz, `.env.example` dan `.env` yarating va Telegram qiymatlarini kiriting.

## Tekshirish va ishga tushirish
```bash
bash scripts_validate.sh
bash start.sh
```

`start.sh` Cloudflare Quick Tunnel ochadi, bo‘sh port tanlaydi, `APP_URL` va `PORT` ni `.env` ga saqlaydi, FastAPI health endpointini tekshiradi va bot bilan birga ishga tushiradi. `cloudflared` va Python kutubxonalari oldindan o‘rnatilgan bo‘lishi kerak.

## Auto Clock’ni tekshirish
1. Web App → Profil → Telegram va avtomatlashtirish → Auto Clock.
2. Ulangan akkaunt ID si to‘g‘ri ekaniga ishonch hosil qiling.
3. Toggle’ni bir marta bosing. `YOQILMOQDA` animatsiyasi ko‘rinadi. Qayta-qayta bosmang.
4. Server MTProto profilini yozib, qayta o‘qigandan keyin `FAOL` va oxirgi tasdiqlangan vaqt ko‘rinadi.
5. Vaqtinchalik Telegram xatosida `YOQISH QAYTA URINADI` va sabab ko‘rsatiladi. ON tanlovi saqlanadi.
6. O‘chirishda `O‘CHIRILMOQDA` ko‘rinadi. `O‘CHIQ` holati faqat asl profil qaytarilgandan keyin ko‘rsatiladi.

## Muhim
`APP_MASTER_KEY` ni yangidan yaratib eski `.env` ustiga yozmang: avval saqlangan sessiyalarni ochib bo‘lmay qolishi mumkin. Telegram API vaqtinchalik cheklovlari yoki FloodWait bo‘lsa, profil yangilanishi kechikishi mumkin; tizim xato va retry vaqtini ko‘rsatadi.
