# Saudi Laws · الأنظمة السعودية (saudi-laws)

الأنظمة السعودية، مجانية ومتاحة للجميع: كل مادة بنصها ومصدرها، مربوطة بالقرارات واللوائح اللي تحيل إليها، وبالسوابق القضائية اللي طبّقتها. وتشتغل كخادم MCP تربطه بأي نموذج.

Open Saudi statutes: every article with its source, linked to the regulations and decisions it delegates to and to the published judgments that apply it, served over MCP.

الخطة ونموذج البيانات: [docs/PLAN.md](docs/PLAN.md) · الموقع العام وخادم MCP المستضاف: [docs/WEB-SPEC.md](docs/WEB-SPEC.md) · النشر: [deploy/README.md](deploy/README.md)

## التشغيل

```bash
pip install -e .[dev]
saudi-laws fetch-boe <رقم_النظام_في_هيئة_الخبراء> <slug>   # من جهاز عادي، مواقع الحكومة ترفض السحابة
saudi-laws detect <slug>                                    # يستخرج الإحالات («يصدر الوزير»، «تحدد اللائحة»)
saudi-laws build                                            # يبني build/saudi-laws.db
pytest
```

إذا ما اشتغل الجلب المباشر: احفظ صفحة النظام من المتصفح ثم `saudi-laws import-boe page.html <id> <slug>`.

## ربطه بـ Claude

في Claude Desktop (`claude_desktop_config.json`) أو Claude Code (`.mcp.json`):

```json
{
  "mcpServers": {
    "saudi-laws": {
      "command": "saudi-laws-mcp",
      "env": { "SAUDI_LAWS_DB": "/المسار/إلى/build/saudi-laws.db" }
    }
  }
}
```

أو كخادم HTTP: `saudi-laws-mcp --http --port 8000`.

## الأدوات

| الأداة | وش تسوي |
|---|---|
| `list_laws` | قائمة الأنظمة واللوائح والقرارات |
| `get_law` | بيانات النظام ومصدره ومواده واللوائح الصادرة تحته |
| `get_article` | المادة: نصها، تعديلاتها، إحالاتها وما يملؤها، ومن يحيل إليها، والسوابق |
| `search_articles` | بحث نصي يتجاهل التشكيل والهمزات و«و/ب/ال» |
| `find_delegations` | الإحالات حسب النظام أو الحالة أو الجهة |
| `get_precedent` | الحكم ومبدؤه والمواد اللي طبّقها |

## تنبيه
النص كما ينشره مصدره الرسمي وقت الجلب، والمرجع هو المصدر. الإحالات اللي حالتها `detected` استخرجتها الآلة ولم يراجعها أحد.

## Data sources (as of 2026-12-06)

- Laws: Bureau of Experts (laws.boe.gov.sa), 489 laws.
- Executive regulations, rules and decisions: issuing bodies' sites, Umm al-Qura (new site and the old archive), the National Center for Archives and Records, Ministry of Human Resources, Ministry of Commerce, Qadha editions. 4,218 instruments.
- Precedents: Ministry of Justice judgments portal; each judgment is linked to the articles its text cites (`find_precedents`).
- Every link between a delegation and the instrument that fills it, and every judgment citation, is automatic and not yet reviewed by a person.
