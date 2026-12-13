# نُسخة · Nuskha

مشروع مفتوح المصدر من قرينة للبحث في الأنظمة السعودية عبر الويب وMCP. يجمع نص المادة ومصدرها وتعديلاتها ويعرض الإحالات إلى اللوائح والقرارات والأحكام المستشهِدة بها.

Nuskha is an open-source Arabic-first research tool for Saudi legislation. It brings article text, source links, amendment notes, and related instruments into a searchable web app and MCP server. Judgment links record citations; a citation alone does not establish that the court applied the article.

[نموذج البيانات](docs/PLAN.md) · [الموقع وخادم MCP](docs/WEB-SPEC.md) · [النشر](deploy/README.md)

## جرّب بدون تنزيل الأرشيف · Quick start

From the repository root with Python 3.11 or later, install the package and build a tiny SQLite database from fictional fixtures. No API key or live government fetch is needed for this example. The commands below use Bash; on Windows, use WSL or substitute the virtual environment’s PowerShell activation command.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -c "from pathlib import Path; from saudi_laws.store import build; Path('build').mkdir(exist_ok=True); print(build(Path('tests/fixtures/data'), Path('build/demo.db')))"
python -m pytest -q tests/test_store_and_mcp.py
```

Connect your local MCP client to the absolute path of `saudi-laws-mcp` inside the virtual environment. Set `SAUDI_LAWS_DB` to the absolute path of `build/demo.db`. Call `get_article` with `{"law":"demo-law","article":"2"}`. The fixture returns a test source (`about:test`), a linked decision (`demo-regulation`), and a citing judgment (`demo-1`). These are fictional records, not legal authorities.

في العينة التجريبية تقدر تتبع المادة إلى مصدرها وقرارها المرتبط والحكم المستشهِد بها، دون بناء قاعدة البيانات الكاملة.

## بناء قاعدة البيانات الكاملة · Full data build

```bash
python -m pip install -e '.[dev]'
saudi-laws fetch-boe <رقم_النظام_في_هيئة_الخبراء> <slug>   # اختياري: لجلب نظام من المصدر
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
| `get_precedent` | الحكم ومصدره والمواد التي استشهد بها |

## تنبيه
النص كما ينشره مصدره الرسمي وقت الجلب، والمرجع هو المصدر. الإحالات اللي حالتها `detected` استخرجتها الآلة ولم يراجعها أحد.

## مصادر البيانات · Data sources (2026-12-06 snapshot)

- Laws: Bureau of Experts (laws.boe.gov.sa), 489 laws.
- Executive regulations, rules and decisions: issuing bodies' sites, Umm al-Qura (new site and the old archive), the National Center for Archives and Records, Ministry of Human Resources, Ministry of Commerce, Qadha editions. 4,218 instruments.
- Precedents: Ministry of Justice judgments portal; each judgment is linked to the articles its text cites (`find_precedents`).
- Every link between a delegation and the instrument that fills it, and every judgment citation, is automatic and not yet reviewed by a person.

## المساهمة · Contributing

للإبلاغ عن خطأ، اذكر معرّف النظام ورقم المادة أو معرّف الحكم، وأرفق رابط المصدر الرسمي وموضع النص. لإصلاح الكود، أضف اختبارًا بحالة صغيرة قابلة لإعادة التشغيل. لا ترفق مفاتيح أو ملفات قضايا خاصة أو بيانات شخصية.

For software changes, include a reproducible example and a focused test. For a source correction, include the official URL and article or judgment identifier. Do not attach client documents, personal data, or credentials.

## الترخيص · License

The project’s software is released under the [MIT License](LICENSE). That software license is not a blanket license for third-party texts or judicial records; check source terms and applicable restrictions before redistribution. Nuskha is a research aid, not legal advice or an official publisher.
