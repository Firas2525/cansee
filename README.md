# بوت iChancy على Telegram 🤖

بوت بايثون لإدارة عمليات **iChancy** عبر وسيط **YouChancy Relay API** (`https://youchancy.vercel.app`، منطقة `yul1`)، مبني بـ `aiogram 3` + `aiohttp`، وجاهز للنشر على **Render** بوضع Webhook.

> 🔒 **كل الإعدادات والحساسية خارج البوت بالكامل:** `RELAY_KEY`، `AGENT_USERNAME`، `AGENT_PASSWORD`، `ADMIN_IDS`، `MAINTENANCE`، `ADMINS_ONLY` تُضبط فقط في **Environment Variables** على الخادم. لا توجد أوامر لتغيير الأسرار أو المدراء أو وضع الصيانة من داخل تيليجرام، ولا يوجد تعيين تلقائي للمالك.

## الثوابت المدمجة (من `API.md`)
| العنصر | القيمة |
|---|---|
| Base URL | `https://youchancy.vercel.app` |
| Agent / `parentId` | `2930767` |
| `currencyCode` / `currency` | `NPS` |
| `moneyStatus` | `5` |

## المزايا
- قائمة inline عربية منظمة + أزرار تأكيد لكل عملية مالية.
- إنشاء لاعب جديد (`registerPlayer`) مع تعديل `login/email/password` قبل الإنشاء، أو ربط لاعب موجود.
- إيداع وسحب بعملة `NPS` مع `X-Bot-Account-Id` و`Idempotency-Key` فريد لكل عملية.
- سجل محلي SQLite للاعبين والعمليات (حالات `pending/completed/failed/unknown`)، دون تخزين أي أسرار أو صلاحيات.
- **عدم إعادة الإرسال تلقائياً** عند timeout أو `502/503` التزاماً بـ `API.md`، مع فحص ومطابقة للمدير.
- تجديد تلقائي لتوكن iChancy عند انتهائه أو رفض `401` (لمرة واحدة فقط للعمليات غير المتأكدة).
- لوحة إدارة **للقراءة والتشغيل فقط** (`/admin`): حالة الوسيط والـ egress والتوكن والإحصاءات وتحديث Webhook.
- تنظيف السجلات من أي توكن أو مفتاح، وحماية أولويات الصلاحيات من `ADMIN_IDS` فقط.

## الأوامر
| الأمر | الوظيفة |
|---|---|
| `/start` | القائمة الرئيسية |
| `/balance` | أرصدة `botBalance` و`ichancyBalance` |
| `/register` | إنشاء لاعب تحت `parentId=2930767` |
| `/link <player_id>` | ربط لاعب موجود بحسابك |
| `/players` | لاعبوك |
| `/deposit` / `/withdraw` | إيداع / سحب `NPS` |
| `/operation <id>` | فحص حالة عملية عبر الوسيط |
| `/history` | آخر 10 عمليات محلية |
| `/status` | فحص `/api/health` و`/api/egress` وحالة التوكن |
| `/help` | المساعدة |
| `/admin` *(مدير)* | لوحة القراءة والتشغيل |
| `/signin` *(مدير)* | تجديد توكن iChancy من بيانات الوكيل في البيئة |
| `/egress` *(مدير)* | فحص IP الخروج |
| `/reconcile <id> <completed\|failed> <upstreamStatus>` *(مدير)* | مطابقة عملية معلّقة بعد تحقق يدوي |
| `/setwebhook` *(مدير)* | إعادة تسجيل Webhook |

> صلاحية المدير تُمنح **حصراً** لمن يظهر رقمه في `ADMIN_IDS` (على Render أو في `.env`). يمكن معرفة رقمك عبر @userinfobot.

## التشغيل المحلي
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```
عدّل `.env`:
```env
BOT_TOKEN=<TOKEN_FROM_BOTFATHER>
ADMIN_IDS=<YOUR_TELEGRAM_ID>
RELAY_KEY=...
AGENT_USERNAME=...
AGENT_PASSWORD=...
MODE=polling
```
ثم:
```powershell
python -m bot.main
```

## النشر على Render 🌐
1. ارفع هذا المجلد إلى مستودع GitHub خاص **بدون** ملف `.env` (موجود في `.gitignore`).
2. في Render: **New + → Blueprint** واختر المستودع؛ سيقرأ `render.yaml` تلقائياً.
   - أو: **New + → Web Service** → **Python**، ثم:
     - Build: `pip install --no-cache-dir -r requirements.txt`
     - Start: `python -m bot.main`
     - Health Check Path: `/health`
     - Region: **Montreal** (يوافق `yul1`)
3. في **Environment** اضبط القيم السرية **قبل/فور النشر**:
   - `BOT_TOKEN`
   - `ADMIN_IDS` (رقمك الرقمي؛ بدونه لا يملك أحد صلاحية الإدارة)
   - `RELAY_KEY`
   - `AGENT_USERNAME`
   - `AGENT_PASSWORD`
   - `PUBLIC_BASE_URL` اختياري لأن Render يوفر `RENDER_EXTERNAL_URL` تلقائياً.
   - `MAINTENANCE=1` أو `ADMINS_ONLY=1` عند الحاجة (تُفعّل بإعادة تشغيل الخدمة).
4. بعد اكتمال النشر: أرسل `/start` للبوت، ثم `/status` للتأكد من `region: yul1` و`country: CA`، ثم `/balance`.

### ملاحظات مهمة
- الخطة المجانية على Render تنام بعد ~15 دقيقة بلا طلبات؛ الرسائل الواردة تُوقظ الخدمة تلقائياً عبر Webhook. ولإبقائها حية باستمرار أضف ping دوري إلى `https://<service>.onrender.com/health` (مثل UptimeRobot).
- تغيير أي متغير في Render يُعيد تشغيل الخدمة تلقائياً؛ لا حاجة لأي أمر من داخل البوت.
- **الأمان:** توكن البوت الظاهر في المحادثة يُنصح بتجديده عبر @BotFather (`/revoke`) بعد الانتهاء من الإعداد، وتحديث `BOT_TOKEN` في Render.
- لا تُعد إرسال أي عملية مالية بعد `502/503/timeout`؛ افحص `/operation <id>` و`/balance`، أو استخدم `/reconcile` بعد التحقق يدوياً من سجل iChancy.

## بنية المشروع
```
bot/
├── config.py          # الثوابت والإعدادات من البيئة (قراءة فقط)
├── relay.py           # عميل YouChancy Relay + إدارة التوكن
├── storage.py         # SQLite: مستخدمون، لاعبون، عمليات (بلا أسرار)
├── formatting.py      # الرسائل العربية واللوحات
├── states.py          # حالات FSM
├── middlewares.py     # الصلاحيات من ADMIN_IDS ووضع الصيانة من البيئة
├── helpers.py         # أدوات مشتركة
├── handlers/          # common / account / players / finance / admin
└── main.py            # Webhook (Render) أو Polling (محلي)
render.yaml            # Blueprint للنشر على Render
tests/                 # اختبارات الربط ومعالجة الأوامر
```
