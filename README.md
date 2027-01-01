# خدمة تيليجرام

تطبيق Python خفيف مبني بـ `aiogram 3` و`aiohttp` و`SQLite`، يعمل عبر Webhook عند النشر أو عبر Polling محلياً.

> لا تُرفع ملفات الإعدادات أو المفاتيح إلى المستودع؛ تُضبط كل القيم من متغيرات البيئة على الخادم فقط.

## التشغيل المحلي

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

أنشئ ملف `.env` بمفاتيح التشغيل المطلوبة، ثم شغّل:

```powershell
python -m bot.main
```

## النشر

إنشاء **Web Service** جديد:

- **Runtime:** Python 3
- **Build Command:** `pip install --no-cache-dir -r requirements.txt`
- **Start Command:** `python -m bot.main`
- **Health Check Path:** `/health`
- **Environment:** تُضاف متغيرات التشغيل من لوحة الخدمة.

## البنية

```text
bot/        # التطبيق والمعالجات والتخزين
tools/      # أدوات تشغيل من الخادم
tests/      # اختبارات
```
