# توثيق YouChancy Relay API

هذا المستند يشرح واجهات الوسيط المنشور على Vercel في منطقة Montréal الكندية
(`yul1`). المسارات المالية تستخدم MongoDB كدفتر أستاذ (ledger): لكل حساب رصيد
بوت ورصيد iChancy، ولكل طلب سجل دائم وحالة ومفتاح منع تكرار. لا تُرسل العملية إلى
iChancy إلا بعد حجز الرصيد المحلي داخل MongoDB transaction.

## الرابط الأساسي

```text
https://youchancy.vercel.app
```

جميع الأمثلة التالية تستخدم متغيرين:

```text
<RELAY_KEY>              مفتاح حماية وسيط Vercel
<ICHANCY_ACCESS_TOKEN>   توكن iChancy الناتج من تسجيل دخول ناجح
```

لا تضع القيم الحقيقية في GitHub أو داخل تطبيق Frontend عام.

## القيم الفعلية لهذا المشروع

القيم التالية ثابتة ويمكن استخدامها كما هي:

| الاسم | القيمة الفعلية |
|---|---|
| Base URL | `https://youchancy.vercel.app` |
| Vercel region | `yul1` (Montréal, Canada) |
| Agent/User ID | `2930767` |
| `parentId` لإنشاء لاعب تحت هذا الوكيل | `2930767` |
| `currencyCode` | `NPS` |
| `currency` | `NPS` |
| `moneyStatus` | `5` |

القيم التالية ليست ثابتة ولا يجوز نشرها:

| الاسم | مصدر القيمة |
|---|---|
| `RELAY_KEY` | Environment Variable سرّي داخل Vercel والباك إند |
| `ICHANCY_ACCESS_TOKEN` | `result.accessToken` من استجابة `/api/signin` الناجحة |
| `ICHANCY_REFRESH_TOKEN` | `result.refreshToken` من استجابة `/api/signin` الناجحة |
| `PLAYER_ID` | رقم اللاعب الذي تعيده iChancy؛ يختلف لكل لاعب وليس هو login |
| Agent password | مدير الأسرار في الباك إند، ولا يُكتب داخل الكود أو GitHub |

سبب إبقاء هذه القيم كمتغيرات ليس نقصاً في التوثيق: نشر `RELAY_KEY` أو Access
Token داخل المستودع يمنح أي قارئ صلاحية استدعاء المسارات المالية. كذلك لا يمكن
استبدال `PLAYER_ID` برقم الوكيل `2930767`؛ فهما رقمان مختلفان.

## فهرس المسارات

| Method | Path | Relay key | iChancy token | الوظيفة |
|---|---|---:|---:|---|
| `GET` | `/api/health` | لا | لا | فحص الخدمة ومنطقة التنفيذ |
| `GET` | `/api/egress` | نعم | لا | عرض IP ودولة الخروج |
| `POST` | `/api/signin` | نعم | لا | تسجيل دخول الوكيل واستلام التوكنات |
| `POST` | `/api/register-player` | نعم | نعم | إنشاء لاعب تابع لوكيل |
| `POST` | `/api/deposit-to-player` | نعم | نعم | إيداع NPS للاعب |
| `POST` | `/api/withdraw-from-player` | نعم | نعم | سحب NPS من لاعب |
| `GET` | `/api/account` | نعم | لا | قراءة رصيدي الحساب المحليين |
| `POST` | `/api/account` | نعم | لا | إنشاء حساب محلي بصفر رصيد (idempotent) |
| `GET` | `/api/operation` | نعم | لا | قراءة حالة عملية مالية |
| `POST` | `/api/reconcile-operation` | نعم | لا | إتمام/تعويض عملية معلقة بعد التحقق |

## المصادقة والـHeaders

### مفتاح الوسيط

كل المسارات ما عدا `/api/health` تتطلب:

```http
X-Relay-Key: <RELAY_KEY>
```

إذا كان المفتاح مفقوداً أو خاطئاً:

```http
HTTP/1.1 401 Unauthorized
Content-Type: application/json
```

```json
{
  "error": "Invalid relay key"
}
```

### توكن iChancy

المسارات المحمية الخاصة باللاعبين تتطلب:

```http
Authorization: Bearer <ICHANCY_ACCESS_TOKEN>
```

### حساب البوت ومنع تكرار العملية

المسارات المالية تتطلب معرف الحساب المحلي:

```http
X-Bot-Account-Id: telegram:123456
Idempotency-Key: telegram-order-12345
```

يمكن وضع `botAccountId` داخل JSON بدلاً من `X-Bot-Account-Id`. الأفضل استخدام
Header ثابت، ويفضل إرسال `Idempotency-Key` فريد لكل طلب. إذا غاب المفتاح يستخدم
الوسيط `comment` كمفتاح احتياطي.

لا تضع كلمة `Bearer` مرتين. في Postman، عند اختيار **Bearer Token**، الصق
قيمة التوكن فقط.

### طلبات JSON

كل مسارات `POST` تتطلب:

```http
Content-Type: application/json
Accept: application/json
```

الحد الأقصى للـBody هو `16 KiB`. الحقول الإضافية غير المعروفة لا يتم تمريرها
إلى iChancy.

## قواعد الاستجابة المشتركة

- كل الاستجابات تستخدم `Cache-Control: no-store`.
- المسارات التي تتصل بـiChancy تعيد Header باسم `X-Upstream-Status` يحتوي
  حالة HTTP الأصلية القادمة من iChancy.
- استجابة iChancy تُعاد كما هي، لذلك قد يكون `status: true` داخل JSON مع حالة
  HTTP فاشلة أو مع `result: false`.
- مهلة الاتصال بـiChancy هي 20 ثانية، والحد الأقصى لتنفيذ دالة Vercel هو 30 ثانية.

## أخطاء الوسيط المشتركة

| HTTP | المعنى | مثال |
|---:|---|---|
| `400` | JSON أو حقول الطلب غير صحيحة | `Request body must be valid JSON` |
| `401` | `X-Relay-Key` خاطئ أو Bearer token مفقود/غير صالح | `Invalid relay key` |
| `405` | Method غير مدعوم | `Method not allowed` |
| `413` | Body أكبر من 16 KiB | `Request body is too large` |
| `415` | `Content-Type` ليس JSON | `Content-Type must be application/json` |
| `500` | `RELAY_KEY` غير مضبوط في Vercel | `RELAY_KEY is not configured` |
| `503` | MongoDB غير مضبوط/متعذر أو العملية تحتاج مطابقة | `MONGODB_URI is not configured` |
| `409` | رصيد غير كافٍ أو عملية قيد التنفيذ | `INSUFFICIENT_BALANCE` |
| `502` | تعذر الاتصال بـiChancy أو انتهت المهلة | `Upstream request failed` |

إذا وُجد `X-Upstream-Status`، فالاستجابة وصلت من iChancy. إذا لم يوجد، فالخطأ
صدر من الوسيط قبل إرسال الطلب إلى iChancy.

---

## 1. فحص الخدمة

```text
GET /api/health
```

هذا المسار عام ولا يحتاج أي Header.

### cURL

```bash
curl --request GET \
  'https://youchancy.vercel.app/api/health'
```

### استجابة ناجحة

```http
HTTP/1.1 200 OK
```

```json
{
  "status": "ok",
  "region": "yul1",
  "ledger": {
    "mongoConfigured": true
  }
}
```

`yul1` تعني أن دالة Vercel تعمل في Montréal، كندا.

---

## 2. فحص عنوان الخروج

```text
GET /api/egress
```

يفحص عنوان IP الذي تستخدمه دالة Vercel عند الاتصال بالإنترنت.

### Headers

```http
X-Relay-Key: <RELAY_KEY>
```

### cURL

```bash
curl --request GET \
  'https://youchancy.vercel.app/api/egress' \
  --header 'X-Relay-Key: <RELAY_KEY>'
```

### استجابة ناجحة

```json
{
  "ip": "16.52.32.46",
  "country": "CA"
}
```

قد يتغير الـIP بين عمليات التنفيذ. القيمة المهمة هي `country: "CA"`.

### أخطاء خاصة

```http
HTTP/1.1 502 Bad Gateway
```

```json
{
  "error": "Could not check outbound location"
}
```

---

## 3. تسجيل دخول الوكيل

```text
POST /api/signin
```

المسار الأصلي الثابت:

```text
https://agents.ichancy.com/global/api/UserApi/signIn
```

يجب استخدام بيانات حساب Agent/Master الذي يستطيع الدخول إلى بوابة
`agents.ichancy.com`، وليس حساب لاعب عادي.

### Headers

```http
Content-Type: application/json
Accept: application/json
X-Relay-Key: <RELAY_KEY>
```

### Body

| الحقل | النوع | مطلوب | الوصف |
|---|---|---:|---|
| `username` | string | نعم | اسم مستخدم أو بريد حساب الوكيل حسب بيانات iChancy |
| `password` | string | نعم | كلمة مرور حساب الوكيل |

```json
{
  "username": "AGENT_USERNAME",
  "password": "AGENT_PASSWORD"
}
```

### cURL

```bash
curl --request POST \
  'https://youchancy.vercel.app/api/signin' \
  --header 'Content-Type: application/json' \
  --header 'Accept: application/json' \
  --header 'X-Relay-Key: <RELAY_KEY>' \
  --data '{
    "username": "AGENT_USERNAME",
    "password": "AGENT_PASSWORD"
  }'
```

### استجابة دخول ناجح

شكل استجابة iChancy المتوقع:

```json
{
  "status": true,
  "html": "",
  "result": {
    "accessToken": "ICHANCY_ACCESS_TOKEN",
    "refreshToken": "ICHANCY_REFRESH_TOKEN"
  },
  "notification": []
}
```

استخدم `result.accessToken` في Header الـAuthorization للمسارات التالية. الوسيط
لا يخزن كلمة المرور أو التوكنات.

### بيانات دخول خاطئة

```http
HTTP/1.1 401 Unauthorized
X-Upstream-Status: 401
```

```json
{
  "status": true,
  "html": "",
  "result": false,
  "notification": [
    {
      "content": "Invalid username or password.",
      "status": "error"
    }
  ]
}
```

---

## 4. إنشاء لاعب

```text
POST /api/register-player
```

المسار الأصلي الثابت:

```text
https://agents.ichancy.com/global/api/UserApi/registerPlayer
```

### Headers

```http
Content-Type: application/json
Accept: application/json
X-Relay-Key: <RELAY_KEY>
Authorization: Bearer <ICHANCY_ACCESS_TOKEN>
```

### Body

| الحقل | النوع | مطلوب | الوصف |
|---|---|---:|---|
| `player.email` | string | نعم | بريد جديد وفريد للاعب |
| `player.password` | string | نعم | كلمة المرور المؤقتة للاعب |
| `player.parentId` | string أو number | نعم | `affiliateId` أو User ID للوكيل الأب |
| `player.login` | string | نعم | اسم دخول جديد وفريد للاعب |
| `player.botAccountId` | string | اختياري | ينشئ الحساب المحلي بصفر رصيد بعد نجاح التسجيل |

```json
{
  "player": {
    "email": "player@example.com",
    "password": "TempPlayer123!",
    "parentId": 2930767,
    "login": "player2930767001",
    "botAccountId": "telegram:123456"
  }
}
```

`parentId` ليس اسم الوكيل ولا `parentAffiliateId`. إذا ظهر حساب الوكيل في لوحة
iChancy برقم `2930767`، فهذا هو الرقم الذي يوضع في `parentId`.

### cURL

```bash
curl --request POST \
  'https://youchancy.vercel.app/api/register-player' \
  --header 'Content-Type: application/json' \
  --header 'Accept: application/json' \
  --header 'X-Relay-Key: <RELAY_KEY>' \
  --header 'Authorization: Bearer <ICHANCY_ACCESS_TOKEN>' \
  --data '{
    "player": {
      "email": "player@example.com",
      "password": "TempPlayer123!",
      "parentId": 2930767,
      "login": "player2930767001"
    }
  }'
```

### استجابة نجاح متوقعة

```json
{
  "status": true,
  "html": "",
  "result": 1,
  "notification": []
}
```

### أخطاء شائعة

```text
Email field contains invalid characters.
Duplicate email
Duplicate login
ParentId property is required
Password should contain at least 3 characters.
```

عند ظهور `422` مع `result: false`، تحقق من أن البريد واسم الدخول جديدان وأن
`parentId` هو رقم الوكيل المرتبط بالتوكن المستخدم.

---

## 5. الإيداع للاعب

```text
POST /api/deposit-to-player
```

المسار الأصلي الثابت:

```text
https://agents.ichancy.com/global/api/UserApi/depositToPlayer
```

### Headers

```http
Content-Type: application/json
Accept: application/json
X-Relay-Key: <RELAY_KEY>
Authorization: Bearer <ICHANCY_ACCESS_TOKEN>
```

### Body

| الحقل | النوع | مطلوب | قاعدة الوسيط |
|---|---|---:|---|
| `amount` | number | نعم | يجب أن يكون أكبر من صفر |
| `comment` | string | نعم | مرجع فريد، من 1 إلى 500 حرف |
| `playerId` | string أو number | نعم | رقم اللاعب، وليس اسم دخوله |
| `currencyCode` | string | نعم | يجب أن يساوي `NPS` |
| `currency` | string | نعم | يجب أن يساوي `NPS` |
| `moneyStatus` | number | نعم | يجب أن يساوي `5` |
| `botAccountId` | string | بديل للـHeader | معرف حساب البوت؛ لا يُرسل إلى iChancy |

```json
{
  "amount": 20000,
  "comment": "telegram-order-12345",
  "playerId": "PLAYER_ID",
  "botAccountId": "telegram:123456",
  "currencyCode": "NPS",
  "currency": "NPS",
  "moneyStatus": 5
}
```

### cURL

```bash
curl --request POST \
  'https://youchancy.vercel.app/api/deposit-to-player' \
  --header 'Content-Type: application/json' \
  --header 'Accept: application/json' \
  --header 'X-Relay-Key: <RELAY_KEY>' \
  --header 'Authorization: Bearer <ICHANCY_ACCESS_TOKEN>' \
  --header 'X-Bot-Account-Id: telegram:123456' \
  --header 'Idempotency-Key: telegram-order-12345' \
  --data '{
    "amount": 20000,
    "comment": "telegram-order-12345",
    "playerId": "PLAYER_ID",
    "currencyCode": "NPS",
    "currency": "NPS",
    "moneyStatus": 5
  }'
```

### استجابة نجاح

تعيد iChancy معلومات الرصيد بعد العملية داخل `result`. يجب اعتبار العملية ناجحة
فقط عند تحقق حالة HTTP ومحتوى `result` معاً.

### أخطاء شائعة من iChancy

```text
Wrong arguments
The amount is greater than you have in Total Available(FROM)
```

### المعاملة المحلية

يُخصم المبلغ من `botBalance` داخل MongoDB transaction وتُحفظ العملية كـ
`pending`. بعد نجاح iChancy تُزاد `ichancyBalance` وتصبح العملية `completed`.
عند الرفض أو timeout يُعاد المبلغ إلى `botBalance` وتصبح العملية `failed`.
إذا نجحت iChancy وتعذر حفظ الإتمام، تعود `503` مع `operationId`؛ افحص
`/api/operation` قبل أي إعادة إرسال.

---

## 6. السحب من لاعب

```text
POST /api/withdraw-from-player
```

المسار الأصلي الثابت:

```text
https://agents.ichancy.com/global/api/UserApi/withdrawFromPlayer
```

### Headers

```http
Content-Type: application/json
Accept: application/json
X-Relay-Key: <RELAY_KEY>
Authorization: Bearer <ICHANCY_ACCESS_TOKEN>
X-Bot-Account-Id: telegram:123456
Idempotency-Key: telegram-withdrawal-12345
```

### Body

| الحقل | النوع | مطلوب | قاعدة الوسيط |
|---|---|---:|---|
| `amount` | number | نعم | يجب أن يكون أصغر من صفر |
| `comment` | string | نعم | مرجع فريد، من 1 إلى 500 حرف |
| `playerId` | string أو number | نعم | رقم اللاعب، وليس اسم دخوله |
| `currencyCode` | string | نعم | يجب أن يساوي `NPS` |
| `currency` | string | نعم | يجب أن يساوي `NPS` |
| `moneyStatus` | number | نعم | يجب أن يساوي `5` |
| `botAccountId` | string | بديل للـHeader | معرف حساب البوت؛ لا يُرسل إلى iChancy |

```json
{
  "amount": -20000,
  "comment": "telegram-withdrawal-12345",
  "playerId": "PLAYER_ID",
  "botAccountId": "telegram:123456",
  "currencyCode": "NPS",
  "currency": "NPS",
  "moneyStatus": 5
}
```

### cURL

```bash
curl --request POST \
  'https://youchancy.vercel.app/api/withdraw-from-player' \
  --header 'Content-Type: application/json' \
  --header 'Accept: application/json' \
  --header 'X-Relay-Key: <RELAY_KEY>' \
  --header 'Authorization: Bearer <ICHANCY_ACCESS_TOKEN>' \
  --header 'X-Bot-Account-Id: telegram:123456' \
  --header 'Idempotency-Key: telegram-withdrawal-12345' \
  --data '{
    "amount": -20000,
    "comment": "telegram-withdrawal-12345",
    "playerId": "PLAYER_ID",
    "currencyCode": "NPS",
    "currency": "NPS",
    "moneyStatus": 5
  }'
```

### أخطاء شائعة من iChancy

```text
Wrong arguments
Amount is greater than account balance
```

إذا أعادت iChancy حالة HTTP `200` لكن كانت `result` مصفوفة فارغة (`[]`)، يعتبرها
الوسيط رفضاً للعملية ويرجع `422`؛ لا تُسجّل العملية كسحب ناجح.

يُحجز مقدار السحب من `ichancyBalance` داخل MongoDB transaction. عند نجاح iChancy
تُضاف القيمة الموجبة إلى `botBalance`. عند الفشل يُعاد الحجز إلى
`ichancyBalance` وتُسجل العملية `failed`.

---

## 7. الحساب المحلي والأرصدة

### إنشاء حساب محلي

```text
POST /api/account
X-Relay-Key: <RELAY_KEY>
X-Bot-Account-Id: telegram:123456
```

ينشئ الحساب مرة واحدة بصفر `botBalance` وصفر `ichancyBalance`. الطلب idempotent،
ولا يسمح هذا المسار بتعديل الرصيد؛ شحن رصيد البوت سيُربط لاحقاً بواجهة المحفظة
الخارجية التي ستزودني بها.

### قراءة الأرصدة

```bash
curl --request GET \
  'https://youchancy.vercel.app/api/account' \
  --header 'X-Relay-Key: <RELAY_KEY>' \
  --header 'X-Bot-Account-Id: telegram:123456'
```

استجابة نموذجية:

```json
{
  "accountId": "telegram:123456",
  "botBalance": "100000",
  "ichancyBalance": "20000",
  "createdAt": "2026-12-30T12:00:00.000Z",
  "updatedAt": "2026-12-30T12:10:00.000Z"
}
```

## 8. مطابقة عملية سابقة

```bash
curl --request GET \
  'https://youchancy.vercel.app/api/operation?operationId=telegram-order-12345' \
  --header 'X-Relay-Key: <RELAY_KEY>' \
  --header 'X-Bot-Account-Id: telegram:123456'
```

حالات العملية هي `pending`، `completed`، أو `failed`. الحالة `pending` بعد رجوع
`503` تعني أن iChancy قد تكون نفذت الطلب لكن خطوة دفتر الأستاذ لم تُحفظ؛ يجب
إيقاف إعادة الإرسال حتى تتم المطابقة اليدوية أو آلية reconciliation.

## 9. ضمانات المعاملة والموارد

- خصم الرصيد المحلي وإنشاء سجل العملية يحدثان داخل MongoDB transaction واحدة.
- لا يوجد retry تلقائي للطلب المالي بعد timeout، حتى لا يتكرر الشحن في iChancy.
- MongoClient واحد يُعاد استخدامه بين استدعاءات Vercel، مع `maxPoolSize` قابل
  للضبط لتقليل استهلاك الاتصالات.
- الفهارس محدودة إلى الحقول المستخدمة في المطابقة والاستعلامات الزمنية.
- كلمات المرور وBearer tokens لا تُخزّن؛ سجل التدقيق يخزن hashes للهوية ويخفي
  الحقول السرية.
- التكامل مع محفظة البوت الخارجية سيُضاف كـprovider مستقل؛ لا نعتبر تحويل
  المحفظة ناجحاً حتى يصل تأكيدها وتُسجل حركة ledger مقابلة.

## 10. مطابقة عملية معلقة

استخدم هذا المسار فقط بعد فحص سجل iChancy يدوياً أو عبر API موثوق. لا ترسل
`outcome: completed` لمجرد أن طلب HTTP انتهى بمهلة.

```bash
curl --request POST \
  'https://youchancy.vercel.app/api/reconcile-operation' \
  --header 'Content-Type: application/json' \
  --header 'X-Relay-Key: <RELAY_KEY>' \
  --header 'X-Bot-Account-Id: telegram:123456' \
  --data '{
    "operationId": "telegram-order-12345",
    "direction": "deposit",
    "outcome": "completed",
    "upstreamStatus": 200,
    "upstreamBody": "{\\"status\\":true}"
  }'
```

للتعويض استخدم `outcome: failed` مع `reason`. المسار idempotent؛ لا يضيف أو
يخصم الرصيد مرتين إذا كانت العملية مكتملة مسبقاً.

---

## استخدام Postman

1. أنشئ Environment جديداً.
2. أضف المتغيرات التالية:

```text
baseUrl = https://youchancy.vercel.app
relayKey = قيمة RELAY_KEY السرية من Vercel
accessToken = result.accessToken من آخر تسجيل دخول ناجح
agentId = 2930767
playerId = رقم اللاعب الفعلي من iChancy
botAccountId = telegram:123456
operationId = قيمة فريدة لكل عملية مالية
```

3. استخدم URL مثل:

```text
{{baseUrl}}/api/register-player
```

4. أضف Headers:

```text
X-Relay-Key: {{relayKey}}
Authorization: Bearer {{accessToken}}
Content-Type: application/json
Accept: application/json
```

5. بعد تسجيل الدخول بنجاح يمكن حفظ التوكن تلقائياً في **Post-response Script**:

```javascript
const body = pm.response.json();

if (body?.result?.accessToken) {
  pm.environment.set('accessToken', body.result.accessToken);
}
```

لا تطبع التوكن في Console ولا تحفظه في Collection منشورة.

## تسلسل استخدام الباك إند

```text
1. GET  /api/health
2. POST /api/signin
3. خزّن accessToken وrefreshToken بأمان على الخادم
4. POST /api/register-player عند الحاجة
5. استخدم playerId في عمليات الإيداع والسحب
6. تحقّق من نتيجة كل عملية مالية قبل تنفيذ الطلب التالي
```

هذا المشروع لا يوفر حالياً مساراً لتحديث `refreshToken`. عند انتهاء access token،
نفّذ تسجيل الدخول مجدداً أو أضف مسار refresh مخصصاً قبل تشغيل النظام في الإنتاج.

## ملاحظات أمان وتشغيل

- استخدم هذه الواجهات من Backend موثوق، وليس مباشرة من المتصفح أو تطبيق العميل.
- غيّر `RELAY_KEY` فوراً إذا ظهر في سجل أو مستودع أو لقطة شاشة عامة.
- لا تسجل كلمات المرور أو Bearer tokens أو Bodies المالية.
- لا تعتمد على `comment` كضمان تقني لمنع التكرار.
- خزّن حالة طلبات الإيداع والسحب في قاعدة بياناتك مع مرجع فريد وحالة
  `pending/succeeded/failed/unknown`.
- عند نتيجة `unknown` بسبب timeout، نفّذ reconciliation قبل إعادة المحاولة.
- تحقّق دائماً أن `playerId` يتبع الوكيل صاحب التوكن.

## متغيرات Vercel

| المتغير | مطلوب | الوصف |
|---|---:|---|
| `RELAY_KEY` | نعم | مفتاح حماية جميع المسارات غير العامة |
| `UPSTREAM_URL` | لا | تغيير مسار sign-in الافتراضي |
| `REGISTER_PLAYER_UPSTREAM_URL` | لا | تغيير مسار registerPlayer الافتراضي |
| `DEPOSIT_PLAYER_UPSTREAM_URL` | لا | تغيير مسار depositToPlayer الافتراضي |
| `WITHDRAW_PLAYER_UPSTREAM_URL` | لا | تغيير مسار withdrawFromPlayer الافتراضي |
| `MONGODB_URI` | نعم للرصيد والتدقيق | MongoDB Atlas connection string؛ لا تضعه في GitHub |
| `MONGODB_DB` | لا | اسم القاعدة، الافتراضي `youchancy` |
| `MONGODB_MAX_POOL_SIZE` | لا | حد الاتصالات، الافتراضي `5` |

في التشغيل الطبيعي لا تحتاج ضبط المتغيرات الاختيارية؛ المسارات الأصلية مثبتة داخل
الكود.

## استكشاف الأخطاء

### `result: "ex"` مع 401

توكن iChancy مفقود أو غير صالح أو منتهي. سجّل الدخول مجدداً واستخدم
`result.accessToken`، وليس `refreshToken` ولا `RELAY_KEY`.

### Cloudflare HTML أو 403

iChancy حجبت IP الخروج. افحص `/api/egress` وتأكد أن `country` تساوي `CA`.
وجود منطقة كندية لا يضمن أن WAF لدى الطرف الثالث سيقبل كل IP تابع لمزود سحابي.

### `422 Unprocessable Entity`

الطلب وصل إلى iChancy لكنه رُفض منطقياً. راجع `notification`، وتحقق من IDs،
الإشارة الصحيحة للمبلغ، الرصيد، وتفرّد البريد واسم الدخول.

### `502 Upstream request failed`

لم يحصل الوسيط على استجابة صالحة خلال المهلة. لا تعِد عملية مالية مباشرة؛ افحص
الرصيد وسجل المعاملات أولاً.
