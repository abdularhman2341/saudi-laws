# جلب قرارات لجان الفصل في المنازعات

تحقّقنا من المصادر في 2026-12-06 من جهاز داخل السعودية:

| المصدر | ما ينشره | ما يجلبه السكريبت |
|---|---|---|
| `gstc` الأمانة العامة للجان الزكوية والضريبية والجمركية (gstc.gov.sa) | قرارات فردية PDF: 1434-1439هـ، 2020، 2021، و«النشر الفوري للقرارات»؛ ومدونات سنوية للقرارات والمبادئ والدفوع (حتى 2025) | الكل، ومعه اللجان الجمركية |
| `crsd` الأمانة العامة للجان الفصل في منازعات الأوراق المالية (crsd.gov.sa) | 2,646 قرار لجنة الفصل و3,466 قرار استئناف (مختزلة، PDF)، النشرة القضائية، صفحات المبادئ | الكل |
| `idc` لجان المنازعات والمخالفات التأمينية (idc.gov.sa) | صفحة القرارات مكتوب فيها «القرارات قيد النشر»؛ المنشور مدونتا المبادئ والسوابق فقط | المدونتان |
| `bfc` لجان المنازعات المصرفية والتمويلية (bfc.gov.sa) | مدونة المبادئ القضائية فقط | المدونة |
| التسوية الودية العمالية (الموارد البشرية) | لا تُنشر محاضرها | لا شيء |

يشتغل على جهازك فقط (المواقع الحكومية ترفض السحابة). يكمل من حيث وقف، وينتظر إذا انقطع النت.
النص يُستخرج من طبقة النص في PDF عبر `pdfminer.six`، حرفاً حرفاً من اليمين لليسار مع إرجاع الأرقام والإنجليزي لترتيبها (`text_version` 2).
اللي ما له طبقة نص يتعلّم `needs_ocr`. نصوص الإصدار 1 (الأرقام وترتيب الكلمات فيها مقلوبة) تُعاد تلقائياً من ملفات PDF المحفوظة عند أول تشغيل، بدون تحميل جديد.

```powershell
$env:PYTHONIOENCODING="utf-8"
python -m pip install pdfminer.six
python D:\qarina\tools\committees\committees_fetch.py --limit 5 --no-push     # تجربة: 5 ملفات
python D:\qarina\tools\committees\committees_fetch.py                         # الكل، طلب كل ~3 ثوان، دفع كل 500 وثيقة
python D:\qarina\tools\committees\committees_fetch.py --sources crsd,idc,bfc  # مصادر محددة
python D:\qarina\tools\committees\committees_fetch.py --push-only             # دفع اللي انجلب الحين
python D:\qarina\tools\committees\committees_fetch.py --refresh-lists         # لاحقاً: جلب الجديد فقط
```

- الخام: `D:\qarina\data\saudi-laws\committees\<source>\` (`lists/`، `items.jsonl`، `pdf/`، `text/`، `index.jsonl`).
- المدفوع: فرع `data/boe-all`، المجلد `raw/committees/<source>/` (`shards/docs-NNNN.jsonl.gz`، `list.jsonl.gz`، `progress.json`). ملفات PDF تبقى على الجهاز.
- كل سطر في الشظية: `id, source, kind (decision|appeal_decision|compendium|principles|bulletin), number, date_hijri, listed_date_hijri,
  date_gregorian, appeal_of, body, city, collection, title, url, pdf_sha256, html_sha256, pages, text (الصفحات مفصولة بـ \f),
  text_method, text_quality, needs_ocr, fetched_at`.
- `listed_date_hijri` في gstc هو تاريخ نشر الملف في الموقع وليس تاريخ القرار. `date_gregorian` و`appeal_of` مستخرجة آلياً من أول النص، وقد تكون فارغة.
- المدونات تجمع قرارات كثيرة في ملف واحد؛ تقسيمها شغل المحمّل.
