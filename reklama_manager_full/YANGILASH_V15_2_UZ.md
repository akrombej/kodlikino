# V15.2 — Termux’da eski buyruqlar bilan to‘g‘ri yangilash

Bu ZIP ichida barcha fayllar `reklama_manager_full/` ichiga joylangan. Shuning uchun uni `/storage/emulated/0/yanami` ga ochish mavjud loyihangizni yangilaydi.

Avval server ishlayotgan oynada `Ctrl+C` bosing. So‘ng aynan quyidagi buyruqlarni bajaring:

```bash
unzip -o /storage/emulated/0/Download/Reklama_Manager_v15_2_Full_Install_Fix.zip -d /storage/emulated/0/yanami

cd /storage/emulated/0/yanami/reklama_manager_full
```

Versiyani tekshiring:

```bash
cat VERSION
grep -n 'V15.2 · USERBOT' app/static/index.html
```

Natijada `15.2.0` va `V15.2 · USERBOT` ko‘rinishi kerak. Keyin serverni ishga tushiring:

```bash
python -m pip install -r requirements.txt
bash start.sh
```

Yangi Web App’ni ko‘rish uchun Telegram ichidagi avvalgi Web App oynasini to‘liq yoping va bot chatidan qayta oching.

**Ma’lumotlar xavfsizligi:** ZIP `.env`, `APP_MASTER_KEY`, SQLite baza, `data/`, media yoki Telethon sessionlarni o‘z ichiga olmaydi. Bu fayl/papkalarni o‘chirmang.
