# جلب الأحكام القضائية من البوابة القانونية لوزارة العدل

المصدر: <https://laws.moj.gov.sa> («الأحكام القضائية»)، عبر واجهتها العامة `laws-gateway.moj.gov.sa`.
وقت الكتابة (2026-12-06): 39,507 حكم ابتدائي، 15,806 استئناف، 1,754 المحكمة العليا (57,067).

يشتغل على جهازك فقط (المواقع الحكومية ترفض السحابة). يكمل من حيث وقف: أوقفه متى شئت وشغّل نفس الأمر.
إذا انقطع النت ينتظر ويعيد المحاولة بدل ما يطيح.

```powershell
$env:PYTHONIOENCODING="utf-8"
python D:\qarina\tools\judgments\moj_judgments_fetch.py            # الكل، طلب كل ~5 ثوان، دفع كل 1000 حكم
python D:\qarina\tools\judgments\moj_judgments_fetch.py --push-only   # دفع اللي انجلب الحين
```

- الخام: `D:\qarina\data\saudi-laws\judgments\moj\` (`lists/`، `details/`، `index.jsonl`).
- المدفوع: فرع `data/boe-all`، المجلد `raw/judgments/moj/` (`shards/judgments-NNNN.jsonl.gz` كل ملف 1000 حكم، `list.jsonl.gz`، `progress.json`).
- كل سطر في الشظية: `{"id", "list": بيانات القائمة, "detail": الحكم كما أرجعته الواجهة, "sha256", "fetched_at"}`.
  نص الحكم في `detail.judgmentTextofRulling` ونص الاستئناف في `detail.appealTextofRulling` (HTML).
- الأحكام منشورة مجهّلة من المصدر. لا تعدّل النص؛ المرجع هو البوابة.
