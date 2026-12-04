# أنظمة (anzima)

الأنظمة السعودية مفتوحة المصدر: كل مادة بنصها ومصدرها، مربوطة بالقرارات واللوائح اللي تحيل إليها، وبالسوابق القضائية اللي طبّقتها. وتشتغل كخادم MCP تربطه بأي نموذج.

Open Saudi statutes: every article with its source, linked to the regulations and decisions it delegates to and to the published judgments that apply it, served over MCP.

الخطة ونموذج البيانات: [docs/PLAN.md](docs/PLAN.md)

## التشغيل

```bash
pip install -e .[dev]
anzima fetch-boe <رقم_النظام_في_هيئة_الخبراء> <slug>   # من جهاز عادي، مواقع الحكومة ترفض السحابة
anzima detect <slug>                                    # يستخرج الإحالات («يصدر الوزير»، «تحدد اللائحة»)
anzima build                                            # يبني build/anzima.db
pytest
```

إذا ما اشتغل الجلب المباشر: احفظ صفحة النظام من المتصفح ثم `anzima import-boe page.html <id> <slug>`.

## ربطه بـ Claude

في Claude Desktop (`claude_desktop_config.json`) أو Claude Code (`.mcp.json`):

```json
{
  "mcpServers": {
    "anzima": {
      "command": "anzima-mcp",
      "env": { "ANZIMA_DB": "/المسار/إلى/build/anzima.db" }
    }
  }
}
```

أو كخادم HTTP: `anzima-mcp --http --port 8000`.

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
