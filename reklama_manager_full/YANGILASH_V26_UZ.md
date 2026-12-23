# v26 ga yangilash

1. Eski server va bot jarayonini to‘xtating.
2. `.env`, `data/`, SQLite bazasi va Telegram sessiyalarini alohida zaxiralang.
3. `Reklama_Manager_v26.zip` ni mavjud loyiha papkasi ustiga oching.
4. Eski `.env` ni saqlang. `APP_MASTER_KEY`, `BOT_TOKEN`, `TG_API_ID`, `TG_API_HASH` qiymatlarini almashtirmang.
5. AI ishlatmoqchi bo‘lsangiz, `.env` ga haqiqiy `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL` kiriting. Bu ixtiyoriy.
6. Quyidagilarni ishga tushiring:

```bash
cd /storage/emulated/0/yanami/reklama_manager_full
bash scripts_validate.sh
bash start.sh
```

`start.sh` Cloudflare tunnelni yaratadi, mavjud portlar orasidan tanlaydi va `APP_URL`/`PORT` qiymatlarini `.env` ichida yangilaydi.

## Video asosidagi ishlash tartibi

- **Xabarlar:** reklama ichidagi alohida xabarlarni ketma-ket qo‘shing. Matn, knopka, rasm yoki video tanlanadi. Premium format/forward rejimlari alohida.
- **Guruhlar:** Akkauntim, Link yoki Bot manbasidan guruh tanlang; bo‘sh draft ham saqlash mumkin.
- **Rejalar:** tayyor xabarlar va guruhlar to‘plamini birlashtiring, intervalni belgilang, saqlang va keyin alohida ishga tushiring.
- **Shablonlar:** butun reklamani snapshot sifatida saqlang; `Hozir shu` uni yangi/reusable to‘xtatilgan rejaga qo‘llaydi, avtomatik yubormaydi.
- **AI:** matndan uch variant olish uchun provider kaliti sozlangan bo‘lishi kerak.
