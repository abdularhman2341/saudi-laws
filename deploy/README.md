# النشر

## الآن (رابط مؤقت): Render
1. ادخل render.com بحساب GitHub، واسمح له بمستودع `saudi-laws`.
2. New → Blueprint → اختر المستودع. يقرأ `render.yaml` وينشئ خدمة Starter (7 دولار/شهر) وقرص 1 GB للبلاغات.
3. بعد أول بناء (قرابة 5 دقائق) يعطيك رابط `https://saudi-laws-xxxx.onrender.com`.
4. كل دفعة على `main` تنشر لحالها.

## بعد شراء النطاق
- أضف النطاق في Render (Settings → Custom Domains) ثم ضع Cloudflare (مجاني) أمامه للتخزين المؤقت وقياس الزيارات بلا كوكيز.
- اضبط `SITE_URL` على النطاق، و`CF_BEACON_TOKEN` من Cloudflare Web Analytics.
- إيميل المنصة: اضبط `SMTP_*` و`REPORT_TO` فيصل كل بلاغ ومساهمة على الإيميل.

## محليًا
```bash
pip install -e . && saudi-laws build && saudi-laws-web --port 8000
```
MCP على `http://localhost:8000/mcp`.

## استلام البلاغات والمساهمات (3 خيارات جاهزة)
1. **صفحة إدارة محمية مباشرة في الموقع (الأسرع)**: أضف متغير البيئة `ADMIN_TOKEN` بكلمة سر قوية في Render (Environment)، ثم افتح `https://<your-domain>/admin/inbox` لقراءة البلاغات والمساهمات والمرفقات وعبارات البحث بلا نتائج وتأشير ما تمت مراجعته. (بدون `ADMIN_TOKEN` تُغلق الصفحة تلقائيًا برمز 404).
2. **الإرسال الفوري للبريد الإلكتروني (Gmail أو غيره)**: اضبط `SMTP_HOST` (مثل `smtp.gmail.com`)، `SMTP_PORT` (`587` أو `465`)، `SMTP_USER`، `SMTP_PASS` (كلمة مرور التطبيق)، و`REPORT_TO`.
3. **إشعار فوري عبر Webhook (Discord / Slack / n8n / Make)**: أضف `REPORT_WEBHOOK_URL` ليصل إشعار فوري مع كل بلاغ أو مساهمة.

## القائمة الأسبوعية للبلاغات (سطر الأوامر)
`python -c "from saudi_laws.web.inbox import weekly_list; print(weekly_list())"` مع `SAUDI_LAWS_INBOX` يشير لمجلد البلاغات.
