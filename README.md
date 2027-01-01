# بوت iChancy على Telegram 🤖

بوت بايثون متكامل لإدارة عمليات **iChancy** عبر وسيط **YouChancy Relay API** (`https://youchancy.vercel.app`، منطقة `yul1`)، مبني بـ `aiogram 3` + `aiohttp`، وجاهز للنشر على **Render** بوضع Webhook.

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
- سجل محلي SQLite للاعبين والعمليات (حالات `pending/completed/failed/unknown`).
- **عدم إعادة الإرسال تلقائياً** عند timeout أو `502/503` التزاماً بـ `API.md`، مع أمر فحص ومطابقة.
- تجديد تلقائي لتوكن iChancy عند انتهائه أو رفض `401` (لمرة واحدة فقط للعمليات غير المتأكدة).
- لوحة إدارة: ضبط الأسرار، تجديد التوكن، فحص الـ egress، وضع الصيانة، إدارة المدراء، تحديث Webhook.
- حذف رسائل الأسرار تلقائياً، وتنظيف السجلات من أي توكن/مفتاح.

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
| `/signin` *(مدير)* | تسجيل دخول الوكيل |
| `/setkey <key>` *(مدير)* | ضبط `RELAY_KEY` في الذاكرة |
| `/setagent <user> <pass>` *(مدير)* | ضبط بيانات الوكيل في الذاكرة |
| `/reconcile <id> <completed\|failed> <upstreamStatus>` *(مدير)* | مطابقة عملية معلّقة بعد تحقق يدوي |
| `/setadmin <telegram_id>` *(مدير)* | منح/سحب الإدارة |
| `/setwebhook` *(مدير)* | إعادة تسجيل Webhook |

> **أول تشغيل:** إذا تُرك `ADMIN_IDS` فارغاً، أول من يرسل `/start` يصبح **المالك** تلقائياً؛ أرسل `/start` بنفسك فور النشر قبل أي شخص آخر.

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

يمكنك أيضاً ضبط `RELAY_KEY` وبيانات الوكيل أثناء التشغيل عبر `/setkey` و`/setagent` أو من لوحة `/admin` (تُحفظ في ذاكرة العملية فقط).

## النشر على Render 🌐
1. ارفع هذا المجلد إلى مستودع GitHub خاص **بدون** ملف `.env` (موجود في `.gitignore`).
2. في Render: **New + → Blueprint** واختر المستودع؛ سيقرأ `render.yaml` تلقائياً.
   - أو: **New + → Web Service** → **Python**، ثم:
     - Build: `pip install --no-cache-dir -r requirements.txt`
     - Start: `python -m bot.main`
     - Health Check Path: `/health`
     - Region: **Montreal** (يوافق `yul1`)
3. في **Environment** أضف القيم السرية:
   - `BOT_TOKEN`
   - `RELAY_KEY`
   - `AGENT_USERNAME`
   - `AGENT_PASSWORD`
   - `ADMIN_IDS` (اختياري؛ رقم تيليجرام الخاص بك)
   - `PUBLIC_BASE_URL` اختياري لأن Render يوفر `RENDER_EXTERNAL_URL` تلقائياً.
4. بعد اكتمال النشر: أرسل `/start` للبوت، ثم `/status` للتأكد من `region: yul1` و`country: CA`، ثم `/signin` ثم `/balance`.

### ملاحظات مهمة
- الخطة المجانية على Render تنام بعد ~15 دقيقة بلا طلبات؛ الرسائل الواردة تُوقظ الخدمة تلقائياً عبر Webhook. ولإبقائها حية باستمرار أضف ping دوري إلى `https://<service>.onrender.com/health` (مثل UptimeRobot).
- الأسرار التي تُدخل عبر أوامر `/setkey` و`/setagent` تُفقد عند إعادة تشغيل الخدمة؛ ضبطها في Environment على Render هو الطريقة الدائمة.
- **الأمان:** توكن البوت الظاهر في المحادثة يُنصح بتجديده عبر @BotFather (`/revoke`) بعد الانتهاء من الإعداد إذا كانت المحادثة غير خاصة.
- لا تُعد إرسال أي عملية مالية بعد `502/503/timeout`؛ افحص `/operation <id>` و`/balance`، أو استخدم `/reconcile` بعد التحقق يدوياً من سجل iChancy.

## بنية المشروع
```
bot/
├── config.py          # الثوابت والإعدادات من البيئة
├── relay.py           # عميل YouChancy Relay + إدارة التوكن
├── storage.py         # SQLite: مستخدمون، لاعبون، عمليات
├── formatting.py      # الرسائل العربية واللوحات
├── states.py          # حالات FSM
├── middlewares.py     # الصلاحيات والصيانة وتنظيف الأخطاء
├── helpers.py         # أدوات مشتركة
├── handlers/          # common / account / players / finance / admin
└── main.py            # Webhook (Render) أو Polling (محلي)
render.yaml            # Blueprint للنشر على Render
```
