# v15.7 yangilash — Termux

1. Ishlayotgan server oynasida `Ctrl+C` bosing.
2. ZIP faylni `Download` papkasiga yuklang.
3. Loyihaning ustiga arxivni oching:

```bash
unzip -o /storage/emulated/0/Download/Reklama_Manager_v15_6_Mandatory_Campaign_DM_Premium_Fix.zip -d /storage/emulated/0/yanami
cd /storage/emulated/0/yanami/reklama_manager_full
```

4. Versiyani tekshiring: `cat VERSION` → `15.7.0`.
5. Mavjud Python muhitida kutubxonalarni yangilang va testlarni bajaring:

```bash
python -m pip install -r requirements.txt
bash scripts_validate.sh
```

6. Serverni ishga tushiring: `bash start.sh`.
7. Telegram Web App’ni to‘liq yoping, bot chatidan qayta oching. DM sahifasida `V15.7 · USERBOT` ko‘rinishi kerak.

## Admin chat
`.env` faylingizda quyidagini haqiqiy admin username bilan to‘ldiring (tire va `@` qo‘shmasdan ham bo‘ladi):

```env
ADMIN_USERNAME=your_admin_username
```

`.env` faylni `.env.example` bilan almashtirmang. `APP_MASTER_KEY`ni o‘zgartirmang.

## Saqlanishi shart
Mavjud `.env`, SQLite DB (`*.db`, `*.sqlite*`), `data/`, media, `*.session` va Telegram sessiyalarini o‘chirmang. ZIP ularni o‘z ichiga olmaydi.

## Muhim runtime shartlari
- Bot har bir buyurtma guruhida administrator bo‘lishi va `chat_member` update’larini olishi zarur.
- Buyurtma egasi ham target guruh/kanalda administrator bo‘lishi kerak.
- Hisobga faqat kampaniya yaratilganidan keyingi kuzatilgan/tekshirilgan a’zoliklar kiradi. Telegram Bot API guruhning barcha noma’lum a’zolarini ro‘yxat qilib bermaydi; shuning uchun oldingi a’zolarni yangi natija deb ko‘rsatmaymiz.
- 24/7 nazorat uchun server jarayoni doim ishlashi kerak. Termux’da Android batareya optimizatsiyasi va fon jarayonlari serverni to‘xtatib qo‘yishi mumkin; uzluksiz hosting uchun VPS/server ishonchliroq.
- `∞` per-chat limitni olib tashlaydi, lekin Free/Trial/Premium umumiy kunlik kvotasini olib tashlamaydi.
