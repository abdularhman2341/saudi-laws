# النشر الآمن عالي التوافر لمنظومة قرينة (`qarinaai.com`)

> المخطط المعماري الكامل لمنظومة قرينة (قرينة + نسخة + مداولة + RAG): انظر [`D:\qarina\QARINA-ARCHITECTURE.md`](../../QARINA-ARCHITECTURE.md).

## الترتيب الآمن (Zero-Downtime — لا يتأثر رابط Render الحالي إطلاقًا)

### 1. تجهيز Cloudflare (`R2` + `D1` + `Worker`) قبل أي `git push`
```powershell
cd D:\qarina\saudi-laws\deploy\cloudflare

# تسجيل الدخول مرة واحدة
npx wrangler login

# إنشاء حاوية R2 لتوزيع قاعدة البيانات (10 GB مجانًا بلا رسوم نقل)
npx wrangler r2 bucket create qarina-releases

# إنشاء قاعدة D1 الموحّدة للبلاغات والمراجعات
npx wrangler d1 create qarina-nuskha-inbox
# انسخ database_id الناتج وضعه في wrangler.toml ثم طبّق المخطط:
npx wrangler d1 execute qarina-nuskha-inbox --remote --file=schema.sql

# ضبط السر الداخلي المشترك (احفظه لـ Railway وRender)
npx wrangler secret put INTERNAL_API_SECRET

# نشر الـ Worker
npx wrangler deploy
```

### 2. إضافة سجلات DNS في Cloudflare لنطاق `qarinaai.com`
أضف سجلات `A` مع تفعيل السحابة البرتقالية (**Proxied**) تشير إلى `192.0.2.1`:
- `@` (`qarinaai.com`)
- `www`
- `nuskha`
- `laws`
- `mudawala`

### 3. رفع قاعدة البيانات المضغوطة (`451 MB`) إلى R2
```powershell
cd D:\qarina\saudi-laws
& D:\qarina\saudi-laws\.venv\Scripts\saudi-laws.exe release --skip-build --compress gz --upload-r2 qarina-releases
```

### 4. إضافة متغيرات البيئة في **Render** أولًا (قبل `git push`) ثم في **Railway**

| المتغير | القيمة |
|---|---|
| `SITE_URL` | `https://nuskha.qarinaai.com` |
| `SAUDI_LAWS_DB_URL` | `https://nuskha.qarinaai.com/internal/db/saudi-laws.db.gz` |
| `SAUDI_LAWS_QUALITY_URL` | `https://nuskha.qarinaai.com/internal/db/saudi-laws.db.quality.json` |
| `SAUDI_LAWS_MANIFEST_URL` | `https://nuskha.qarinaai.com/internal/db/manifest.json` |
| `QARINA_D1_API_URL` | `https://nuskha.qarinaai.com` |
| `QARINA_INTERNAL_TOKEN` | نفس قيمة `INTERNAL_API_SECRET` في Cloudflare Worker |
| `SAUDI_LAWS_CACHE_MB` | `128` على Railway، و`16` على Render |
| `ADMIN_TOKEN` | كلمة سر قوية لـ `/admin/inbox` و`/admin/review` |
| `REVIEWER_TOKENS` | اختياري للمحامين المتطوعين: `اسم1:رمز1,اسم2:رمز2` |

### 5. رفع الكود على GitHub (`git push`) وتفعيل Railway
- بعد ضبط المتغيرات في Render، نفّذ `git push origin main` ← يتحدّث Render تلقائيًا بصفر توقف.
- اربط مستودع `saudi-laws` في **Railway** وضع رابطي Railway وRender الفعليين في `PRIMARY_ORIGIN` و`STANDBY_ORIGIN` داخل `deploy/cloudflare/wrangler.toml` ثم أعد `npx wrangler deploy`.
