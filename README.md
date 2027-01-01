# بوت iChancy على Telegram 🤖

بوت بايثون لإدارة عمليات **iChancy** عبر وسيط **YouChancy Relay API** (`https://youchancy.vercel.app`، منطقة `yul1`)، مبني بـ `aiogram 3` + `aiohttp`، وجاهز للنشر على **Render** بوضع Webhook.

> 🔒 **لا يوجد مالك ولا مدير داخل البوت إطلاقاً.** كل مستخدم يرى الواجهة والأوامر نفسها تماماً، ولا تُخزَّن أي هوية مميّزة أو صلاحية في قاعدة البيانات أو السجلات أو الرسائل. الأسرار والتشغيل يُضبطان فقط من **Environment Variables** على الخادم، وأي تدخل إداري يُنفَّذ من الخادم عبر `tools/relay_cli.py` لا عبر تيليجرام.

## الثوابت المدمجة (من `API.md`)
| العنصر | القيمة |
|---|---|
| Base URL | `https://youchancy.vercel.app` |
| Agent / `parentId` | `2930767` |
| `currencyCode` / `currency` | `NPS` |
| `moneyStatus` | `5` |

## المزايا
- قائمة inline عربية موحّدة للجميع + أزرار تأكيد لكل عملية مالية.
- إنشاء لاعب جديد (`registerPlayer`) مع تعديل `login/email/password` قبل الإنشاء، أو ربط لاعب موجود.
- إيداع وسحب بعملة `NPS` مع `X-Bot-Account-Id` و`Idempotency-Key` فريد لكل عملية.
- سجل محلي SQLite للاعبين والعمليات (حالات `pending/completed/failed/unknown`)، دون تخزين أي أسرار أو صلاحيات.
- **عدم إعادة الإرسال تلقائياً** عند timeout أو `502/503` التزاماً بـ `API.md`، مع فحص حالة العملية.
- تجديد تلقائي لتوكن iChancy عند انتهائه أو رفض `401` (لمرة واحدة فقط للعمليات غير المتأكدة).
- خصوصية: `/operation` و`/history` تعرضان عمليات صاحب المحادثة فقط.

## الأوامر (متطابقة لجميع المستخدمين)
| الأمر | الوظيفة |
|---|---|
| `/start` | القائمة الرئيسية |
| `/balance` | أرصدة `botBalance` و`ichancyBalance` |
| `/register` | إنشاء لاعب تحت `parentId=2930767` |
| `/link <player_id>` | ربط لاعب موجود بحسابك |
| `/players` | لاعبوك |
| `/deposit` / `/withdraw` | إيداع / سحب `NPS` |
| `/operation <id>` | فحص حالة عملية عبر الوسيط |
| `/history` | آخر 10 عمليات لك |
| `/status` | فحص `/api/health` و`/api/egress` وحالة التوكن |
| `/help` | المساعدة |

## الإدارة من الخادم فقط (خارج تيليجرام)
```powershell
python -m tools.relay_cli health
python -m tools.relay_cli egress
python -m tools.relay_cli signin
python -m tools.relay_cli balance telegram:123456
python -m tools.relay_cli operation <operationId> telegram:123456
python -m tools.relay_cli reconcile <id> <deposit|withdraw> <completed|failed> <upstreamStatus> telegram:123456 [reason]
python -m tools.relay_cli setwebhook https://<service>.onrender.com/webhook
```
لا تُظهر هذه الأداة أي هوية، ولا ترسل رسائل إلى أي مستخدم، وتُشغَّل فقط من طرفية الخادم (أو Render Shell).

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
3. في **Environment** اضبط القيم السرية:
   - `BOT_TOKEN`
   - `RELAY_KEY`
   - `AGENT_USERNAME`
   - `AGENT_PASSWORD`
   - `PUBLIC_BASE_URL` اختياري لأن Render يوفر `RENDER_EXTERNAL_URL` تلقائياً.
   - `MAINTENANCE=1` لإيقاف البوت للجميع مؤقتاً (دون أي استثناء).
4. بعد النشر افحص من الطرفية: `python -m tools.relay_cli health` و`egress` و`signin`.

### ملاحظات مهمة
- الخطة المجانية على Render تنام بعد ~15 دقيقة بلا طلبات؛ الرسائل الواردة تُوقظ الخدمة تلقائياً عبر Webhook. ولإبقائها حية باستمرار أضف ping دوري إلى `https://<service>.onrender.com/health` (مثل UptimeRobot).
- تغيير أي متغير في Render يُعيد تشغيل الخدمة تلقائياً.
- **الأمان:** يُنصح بتجديد توكن البوت عبر @BotFather (`/revoke`) بعد الإعداد، وتحديث `BOT_TOKEN` في Render.
- لا تُعد إرسال أي عملية مالية بعد `502/503/timeout`؛ افحص العملية من `/operation` أو من `tools/relay_cli` قبل أي محاولة جديدة، ولا تستخدم `reconcile` إلا بعد تحقق يدوي من سجل iChancy.

## بنية المشروع
```
bot/
├── config.py          # الثوابت والإعدادات من البيئة (قراءة فقط)
├── relay.py           # عميل YouChancy Relay + إدارة التوكن
├── storage.py         # SQLite: مستخدمون، لاعبون، عمليات (بلا أسرار أو صلاحيات)
├── formatting.py      # الرسائل العربية واللوحات الموحّدة
├── states.py          # حالات FSM
├── middlewares.py     # تسجيل المستخدم ووضع الصيانة العام فقط
├── helpers.py         # أدوات مشتركة
├── handlers/          # common / account / players / finance
└── main.py            # Webhook (Render) أو Polling (محلي)
tools/relay_cli.py     # تحكم إداري من الخادم فقط
render.yaml            # Blueprint للنشر على Render
tests/                 # اختبارات الربط ومعالجة الأوامر
```
