# v15.7 yangilash — Termux

1. Ishlayotgan server oynasida `Ctrl+C` bosing.
2. ZIP ichida `reklama_manager_full/` papkasi mavjud; uni loyihaning ota papkasiga chiqaring.
3. Termux buyruqlari:

```bash
unzip -o /storage/emulated/0/Download/Reklama_Manager_v15_7_AccountConnect_CampaignPrompt_Fix.zip -d /storage/emulated/0/yanami
cd /storage/emulated/0/yanami/reklama_manager_full
```

4. Versiya: `cat VERSION` → `15.7.0`.
5. Mavjud `.env` faylni va `APP_MASTER_KEY`ni almashtirmang. 64 belgili hex kalit endi qo‘llab-quvvatlanadi; mavjud kalitni qayta yaratish shart emas.
6. Python muhitida:

```bash
python -m pip install -r requirements.txt
bash scripts_validate.sh
bash start.sh
```

7. Web App'ni to‘liq yoping va bot chatidan qayta oching. Profil → Telegram akkaunt → “Telegram akkauntni ulash” tugmasi xavfsiz login formasini shu WebView'da ochishi kerak. Agar TG_API_ID/HASH yo‘q bo‘lsa, endi aniq xato matni ko‘rsatiladi.
8. Free foydalanuvchi majburiy guruhga a’zo bo‘lmagan bo‘lsa, asosiy API amallari hanuz bloklanadi. Akkaunt ulash esa sessiyani tayyorlash uchun ruxsat etiladi; bu majburiy guruh talabini bekor qilmaydi.

## Kampaniya bo‘yicha eslatma

Maqsad to‘lgach v15.7 orqali yuborilgan va message ID saqlangan taklif xabarlaridagi tugmalar yopiladi; yangi taklif yuborish to‘xtaydi. v15.6 va undan oldingi versiyalar yuborgan, ID'si bazaga yozilmagan eski xabarlarni Telegram Bot API orqali orqaga qaytib topib tahrirlash imkoni yo‘q. Ommaviy Telegram guruhini botning o‘zi yopib qo‘ya olmaydi: eski tashqi havolani yoki guruhni mustaqil topib kirgan foydalanuvchilar qo‘shilishi mumkin. Maqsad to‘liq bo‘lgan paytda bunday kech/organik a’zolar buyurtmaning pullik natijasini oshirmaydi. Agar haqiqiy a’zo chiqib bo‘sh joy ochilsa, keyingi haqiqiy a’zolik o‘sha joyni to‘ldirishi mumkin. Qayta to‘ldirish faqat hisobga olingan a’zo chiqib, real bo‘sh joy ochilganda davom etadi; 90 kunlik hisoblagich to‘xtamaydi.

`.env`, SQLite, `data/`, media yoki Telethon sessiyalarini o‘chirmang.
