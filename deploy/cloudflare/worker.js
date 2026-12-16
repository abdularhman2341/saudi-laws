import { EmailMessage } from "cloudflare:email";

/**
 * Qarina Ecosystem Edge Router (qarinaai.com)
 *
 * Host routing:
 *  - qarinaai.com / www.qarinaai.com : Qarina Ecosystem Hub (or proxies to QARINA_ORIGIN when live)
 *  - mudawala.qarinaai.com           : Mudawala coming-soon page (or proxies to MUDAWALA_ORIGIN when live)
 *  - laws.qarinaai.com               : 301 canonical redirect -> nuskha.qarinaai.com
 *  - nuskha.qarinaai.com & *.workers.dev :
 *      1. Read-only Edge Caching (Cache API) for statutes, articles, agreements, and judgments
 *      2. Automatic transparent failover: Railway (PRIMARY_ORIGIN) -> Render (STANDBY_ORIGIN)
 *      3. Unified Cloudflare D1 REST API (/internal/inbox/*, /internal/reviews/*)
 *      4. Private Cloudflare R2 DB distribution (/internal/db/*)
 */

const CACHEABLE_PREFIXES = ["/law/", "/judgment/", "/static/", "/principles", "/laws", "/judgments", "/about", "/connect"];
const BYPASS_PREFIXES = ["/admin/", "/mcp", "/report", "/contribute", "/healthz", "/internal/"];

function isCacheableGet(url) {
  if (url.pathname === "/") return true;
  if (BYPASS_PREFIXES.some((p) => url.pathname.startsWith(p))) return false;
  return CACHEABLE_PREFIXES.some((p) => url.pathname.startsWith(p));
}

function cacheTtlFor(pathname) {
  if (pathname.startsWith("/static/")) return 86400;
  if (pathname.startsWith("/law/") || pathname.startsWith("/judgment/")) return 1800;
  return 600;
}

function htmlPage(title, desc, bodyHtml) {
  return new Response(
    `<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>${title}</title>
<meta name="description" content="${desc}">
<meta name="theme-color" content="#0f3b2e">
<style>
:root{--bg:#f4f6f5;--card:#fff;--ink:#13211c;--muted:#52615b;--brand:#0f3b2e;--accent:#0d6b4d;--soft:#e6f2ec;--amber:#7a4f00;--amber-bg:#fff4d9;--line:#d8e0dc}
*{box-sizing:border-box}
body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Tahoma,sans-serif;background:var(--bg);color:var(--ink);line-height:1.75}
.hero{background:linear-gradient(160deg,#0b2b22 0%,#0f3b2e 55%,#15523e 100%);color:#fff;padding:56px 20px 64px;text-align:center}
.hero h1{margin:0 0 12px;font-size:clamp(30px,5vw,44px);letter-spacing:-.01em}
.hero p{margin:0 auto;max-width:680px;color:#cfe2d9;font-size:18px}
.wrap{max-width:1040px;margin:-32px auto 64px;padding:0 20px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:18px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:24px;box-shadow:0 8px 24px rgba(15,59,46,.06);display:flex;flex-direction:column;gap:12px}
.card.live{border-top:4px solid var(--accent)}
.card.wip{border-top:4px solid #c99a2e}
.pill{display:inline-flex;align-items:center;gap:6px;width:fit-content;padding:4px 12px;border-radius:999px;font-size:13px;font-weight:700}
.pill.live{background:var(--soft);color:var(--accent)}
.pill.wip{background:var(--amber-bg);color:var(--amber)}
.card h2{margin:0;font-size:22px}
.card p{margin:0;color:var(--muted);font-size:15px}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;margin-top:auto;padding:11px 18px;border-radius:10px;background:var(--brand);color:#fff;text-decoration:none;font-weight:700;font-size:15px}
.btn:hover{background:#17503f}
.btn.sec{background:transparent;color:var(--brand);border:1px solid var(--line)}
.btn.sec:hover{background:var(--soft)}
footer{text-align:center;color:var(--muted);font-size:14px;padding:24px 20px 44px}
</style>
</head>
<body>
${bodyHtml}
<footer>منظومة قرينة التقنية القانونية · qarinaai.com</footer>
</body>
</html>`,
    {
      status: 200,
      headers: {
        "content-type": "text/html; charset=utf-8",
        "cache-control": "public, max-age=300, s-maxage=1800",
        "x-qarina-origin": "cloudflare-edge",
      },
    }
  );
}

function renderQarinaHub(nuskhaHost, mudawalaHost) {
  return htmlPage(
    "قرينة · منظومة الذكاء والبيانات القانونية السعودية",
    "منظومة قرينة القانونية: نسخة (الأنظمة والأحكام السعودية المفتوحة)، مداولة (تحت التنفيذ)، وقرينة (جاري العمل عليها).",
    `<header class="hero">
      <h1>قرينة · Qarina</h1>
      <p>منظومة تقنية قانونية سعودية متكاملة تجمع بين البيانات التشريعية والقضائية المفتوحة، وأدوات البحث والمراجعة الذكية للمحامين والباحثين.</p>
    </header>
    <main class="wrap">
      <div class="grid">
        <article class="card live">
          <span class="pill live">● متاحة الآن</span>
          <h2>نسخة · الأنظمة والأحكام السعودية</h2>
          <p>مكتبة مفتوحة ومجانية تضم أكثر من 5,033 وثيقة نظامية ولائحة واتفاقية و83,536 حكمًا ومبدأً قضائيًا مع ربط تفاعلي للتفويضات وخادم MCP مباشر للنماذج الذكية.</p>
          <a class="btn" href="https://${nuskhaHost}/">ادخل إلى منصة نسخة ←</a>
        </article>
        <article class="card wip">
          <span class="pill wip">قيد التنفيذ</span>
          <h2>مداولة · Mudawala</h2>
          <p>بيئة العمل والتحليل القانوني للمذكرات والجلسات والمداولات المبنية فوق بنية قرينة الموثّقة. قريبًا على <strong>${mudawalaHost}</strong>.</p>
          <a class="btn sec" href="https://${mudawalaHost}/">حالة إطلاق مداولة</a>
        </article>
        <article class="card wip">
          <span class="pill wip">جاري العمل عليها</span>
          <h2>قرينة · المساعد القانوني الذكي</h2>
          <p>طبقة الاسترجاع الموثّق (RAG) والمُتحقق النظامي والقضائي لمنع الهلوسة وضمان الاستناد الحرفي للنصوص السارية.</p>
          <a class="btn sec" href="https://${nuskhaHost}/connect">جرّب ربط MCP الآن ←</a>
        </article>
      </div>
    </main>`
  );
}

function renderMudawalaComingSoon(nuskhaHost, rootDomain) {
  return htmlPage(
    "مداولة · تحت التنفيذ · قرينة",
    "منصة مداولة تحت التنفيذ ضمن منظومة قرينة القانونية.",
    `<header class="hero">
      <h1>مداولة · Mudawala</h1>
      <p>إحدى منتجات منظومة قرينة — قيد التنفيذ والتطوير حاليًا، وسيتم الإعلان عنها قريبًا.</p>
    </header>
    <main class="wrap" style="max-width:680px">
      <article class="card wip">
        <span class="pill wip">تحت التنفيذ</span>
        <h2>نعمل على تجهيز مداولة الآن</h2>
        <p>حتى يحين موعد إطلاق مداولة، يمكنك استخدام منصة <strong>نسخة</strong> المتاحة مجانًا الآن لتصفح الأنظمة السعودية واللوائح والاتفاقيات والسوابق القضائية وربطها بنماذج الذكاء الاصطناعي.</p>
        <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:8px">
          <a class="btn" href="https://${nuskhaHost}/">تصفّح منصة نسخة الآن ←</a>
          <a class="btn sec" href="https://${rootDomain}/">العودة إلى قرينة</a>
        </div>
      </article>
    </main>`
  );
}

async function constantTimeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string") return false;
  const enc = new TextEncoder();
  const ab = enc.encode(a);
  const bb = enc.encode(b);
  const maxLen = Math.max(ab.length, bb.length, 1);
  const ap = new Uint8Array(maxLen);
  const bp = new Uint8Array(maxLen);
  ap.set(ab);
  bp.set(bb);
  const sameBytes = crypto.subtle.timingSafeEqual(ap, bp);
  return sameBytes && ab.length === bb.length;
}

async function isInternalAuthorized(request, env) {
  const expected = env.INTERNAL_API_SECRET;
  if (!expected) return false;
  const header = request.headers.get("authorization") || "";
  const token = header.startsWith("Bearer ") ? header.slice(7).trim() : "";
  return constantTimeEqual(token, expected);
}

function jsonResp(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

async function handleInternal(request, env, url) {
  if (!(await isInternalAuthorized(request, env))) {
    return jsonResp({ error: "unauthorized" }, 401);
  }

  // Private R2 DB bootstrap & release upload endpoints
  if (url.pathname.startsWith("/internal/db/")) {
    if (!env.QARINA_R2) return jsonResp({ error: "r2_not_bound" }, 503);
    const key = url.pathname.slice("/internal/db/".length);
    if (!key || key.includes("..") || key.startsWith("/")) return jsonResp({ error: "invalid_key" }, 400);
    if (request.method === "GET") {
      const obj = await env.QARINA_R2.get(key);
      if (!obj) return jsonResp({ error: "not_found" }, 404);
      const headers = new Headers();
      obj.writeHttpMetadata(headers);
      headers.set("etag", obj.httpEtag);
      headers.set("cache-control", "private, max-age=300");
      return new Response(obj.body, { status: 200, headers });
    }
    if (request.method === "PUT") {
      const ct = request.headers.get("content-type") || "application/octet-stream";
      const obj = await env.QARINA_R2.put(key, request.body, { httpMetadata: { contentType: ct } });
      return jsonResp({ ok: true, key: obj.key, size: obj.size, etag: obj.httpEtag }, 201);
    }
    if (request.method === "HEAD") {
      const obj = await env.QARINA_R2.head(key);
      if (!obj) return new Response(null, { status: 404 });
      const headers = new Headers();
      obj.writeHttpMetadata(headers);
      headers.set("etag", obj.httpEtag);
      headers.set("content-length", String(obj.size));
      return new Response(null, { status: 200, headers });
    }
  }

  if (url.pathname === "/internal/db-upload/start" && request.method === "POST") {
    if (!env.QARINA_R2) return jsonResp({ error: "r2_not_bound" }, 503);
    const body = await request.json();
    const key = String(body.key || "");
    if (!key || key.includes("..") || key.startsWith("/")) return jsonResp({ error: "invalid_key" }, 400);
    const mu = await env.QARINA_R2.createMultipartUpload(key, {
      httpMetadata: { contentType: String(body.contentType || "application/octet-stream") },
    });
    return jsonResp({ uploadId: mu.uploadId, key: mu.key }, 201);
  }

  if (url.pathname === "/internal/db-upload/part" && request.method === "PUT") {
    if (!env.QARINA_R2) return jsonResp({ error: "r2_not_bound" }, 503);
    const key = url.searchParams.get("key") || "";
    const uploadId = url.searchParams.get("uploadId") || "";
    const partNumber = parseInt(url.searchParams.get("part") || "0", 10);
    if (!key || key.includes("..") || key.startsWith("/") || !uploadId || partNumber < 1) {
      return jsonResp({ error: "invalid_part_params" }, 400);
    }
    const mu = env.QARINA_R2.resumeMultipartUpload(key, uploadId);
    const uploaded = await mu.uploadPart(partNumber, request.body);
    return jsonResp({ partNumber: uploaded.partNumber, etag: uploaded.etag });
  }

  if (url.pathname === "/internal/db-upload/complete" && request.method === "POST") {
    if (!env.QARINA_R2) return jsonResp({ error: "r2_not_bound" }, 503);
    const body = await request.json();
    const key = String(body.key || "");
    const uploadId = String(body.uploadId || "");
    const parts = Array.isArray(body.parts) ? body.parts : [];
    if (!key || key.includes("..") || key.startsWith("/") || !uploadId || !parts.length) {
      return jsonResp({ error: "invalid_complete_params" }, 400);
    }
    const mu = env.QARINA_R2.resumeMultipartUpload(key, uploadId);
    const obj = await mu.complete(parts);
    return jsonResp({ ok: true, key: obj.key, size: obj.size, etag: obj.httpEtag });
  }

  if (!env.QARINA_DB) return jsonResp({ error: "d1_not_bound" }, 503);
  const db = env.QARINA_DB;

  if (request.method === "POST" && url.pathname === "/internal/inbox/items") {
    const body = await request.json();
    const res = await db
      .prepare("INSERT INTO inbox_items (kind, at, data, status) VALUES (?, ?, ?, 'new')")
      .bind(String(body.kind || "report"), String(body.at || new Date().toISOString()), JSON.stringify(body.data || {}))
      .run();
    const newId = res.meta?.last_row_id ?? 0;
    await mailInboxItem(env, String(body.kind || "report"), newId, body.data || {});
    return jsonResp({ id: newId }, 201);
  }

  if (request.method === "GET" && url.pathname === "/internal/inbox/items") {
    const status = url.searchParams.get("status") || "new";
    const limit = Math.min(Math.max(parseInt(url.searchParams.get("limit") || "200", 10) || 200, 1), 500);
    const stmt =
      status === "new" || status === "done"
        ? db.prepare("SELECT id, kind, at, data, status FROM inbox_items WHERE status = ? ORDER BY id DESC LIMIT ?").bind(status, limit)
        : db.prepare("SELECT id, kind, at, data, status FROM inbox_items ORDER BY id DESC LIMIT ?").bind(limit);
    const { results } = await stmt.all();
    return jsonResp({ items: results || [] });
  }

  if (request.method === "POST" && url.pathname === "/internal/inbox/status") {
    const body = await request.json();
    if (!["new", "done"].includes(body.status)) return jsonResp({ error: "invalid_status" }, 400);
    const res = await db
      .prepare("UPDATE inbox_items SET status = ? WHERE id = ?")
      .bind(body.status, Number(body.id))
      .run();
    return jsonResp({ ok: (res.meta?.changes || 0) > 0 });
  }

  if (request.method === "GET" && url.pathname === "/internal/inbox/counts") {
    const { results: stRows } = await db.prepare("SELECT status, count(*) AS c FROM inbox_items GROUP BY status").all();
    const missRow = await db.prepare("SELECT count(*) AS c FROM search_misses").first();
    const bySt = Object.fromEntries((stRows || []).map((r) => [r.status, Number(r.c)]));
    const all = Object.values(bySt).reduce((acc, v) => acc + v, 0);
    return jsonResp({
      new: bySt.new || 0,
      done: bySt.done || 0,
      all,
      misses: Number(missRow?.c || 0),
    });
  }

  if (request.method === "POST" && url.pathname === "/internal/inbox/misses") {
    const body = await request.json();
    const q = String(body.q || "").trim().slice(0, 200);
    if (!q) return jsonResp({ ok: false }, 400);
    const at = String(body.at || new Date().toISOString());
    await db
      .prepare("INSERT INTO search_misses (q, n, last) VALUES (?, 1, ?) ON CONFLICT(q) DO UPDATE SET n = n + 1, last = excluded.last")
      .bind(q, at)
      .run();
    return jsonResp({ ok: true });
  }

  if (request.method === "GET" && url.pathname === "/internal/inbox/misses") {
    const limit = Math.min(Math.max(parseInt(url.searchParams.get("limit") || "50", 10) || 50, 1), 200);
    const { results } = await db.prepare("SELECT q, n, last FROM search_misses ORDER BY n DESC, last DESC LIMIT ?").bind(limit).all();
    return jsonResp({ misses: results || [] });
  }

  if (request.method === "POST" && url.pathname === "/internal/reviews") {
    const b = await request.json();
    if (!b.delegation_id || !["verified", "rejected", "retarget"].includes(b.decision)) {
      return jsonResp({ error: "invalid_review" }, 400);
    }
    await db
      .prepare(
        `INSERT INTO delegation_reviews (delegation_id, law, num, decision, target_law, target_article, reviewer, note, updated_at, synced)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
         ON CONFLICT(delegation_id) DO UPDATE SET
           decision = excluded.decision,
           target_law = excluded.target_law,
           target_article = excluded.target_article,
           reviewer = excluded.reviewer,
           note = excluded.note,
           updated_at = excluded.updated_at,
           synced = 0`
      )
      .bind(
        String(b.delegation_id),
        String(b.law || ""),
        String(b.num || ""),
        String(b.decision),
        b.target_law ? String(b.target_law) : null,
        b.target_article ? String(b.target_article) : null,
        String(b.reviewer || "admin"),
        b.note ? String(b.note) : null,
        String(b.updated_at || new Date().toISOString())
      )
      .run();
    return jsonResp({ ok: true });
  }

  if (request.method === "GET" && url.pathname === "/internal/reviews") {
    const unsyncedOnly = url.searchParams.get("unsynced") === "1";
    const law = url.searchParams.get("law") || "";
    const limit = Math.min(Math.max(parseInt(url.searchParams.get("limit") || "1000", 10) || 1000, 1), 5000);
    let sql = "SELECT * FROM delegation_reviews WHERE 1=1";
    const binds = [];
    if (unsyncedOnly) sql += " AND synced = 0";
    if (law) {
      sql += " AND law = ?";
      binds.push(law);
    }
    sql += " ORDER BY updated_at DESC LIMIT ?";
    binds.push(limit);
    const { results } = await db.prepare(sql).bind(...binds).all();
    return jsonResp({ reviews: results || [] });
  }

  if (request.method === "POST" && url.pathname === "/internal/reviews/mark-synced") {
    const b = await request.json();
    const ids = Array.isArray(b.ids) ? b.ids.map(String).filter(Boolean) : [];
    if (!ids.length) return jsonResp({ updated: 0 });
    const stmts = ids.map((id) => db.prepare("UPDATE delegation_reviews SET synced = 1 WHERE delegation_id = ?").bind(id));
    await db.batch(stmts);
    return jsonResp({ updated: ids.length });
  }

  return jsonResp({ error: "not_found" }, 404);
}

async function fetchOrigin(originBase, request, bodyBuffer, timeoutMs) {
  const inUrl = new URL(request.url);
  const target = new URL(inUrl.pathname + inUrl.search, originBase);
  const headers = new Headers(request.headers);
  headers.set("x-forwarded-host", inUrl.host);
  headers.set("x-forwarded-proto", inUrl.protocol.replace(":", ""));
  headers.delete("host");

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort("origin_timeout"), timeoutMs);
  try {
    const init = {
      method: request.method,
      headers,
      redirect: "manual",
      signal: controller.signal,
    };
    if (request.method !== "GET" && request.method !== "HEAD") {
      init.body = bodyBuffer !== null ? bodyBuffer : request.body;
    }
    return await fetch(target.toString(), init);
  } finally {
    clearTimeout(timer);
  }
}

// ---- Qarina website contact form: POST /api/contact on qarinaai.com -> email to the owner via Email Routing ----
const CONTACT_TO_FALLBACK = "info@qarinaai.com";
const CONTACT_FROM = "site@qarinaai.com";
function b64utf8(str) {
  const bytes = new TextEncoder().encode(str);
  let bin = "";
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin);
}
function mimeWord(str) { return `=?UTF-8?B?${b64utf8(str)}?=`; }
function clean(v, max) { return String(v == null ? "" : v).replace(/\r/g, "").trim().slice(0, max); }
async function handleContact(request, env) {
  if (request.method !== "POST") return jsonResp({ ok: false, error: "method" }, 405);
  if (!env.SEND_EMAIL) return jsonResp({ ok: false, error: "email_not_bound" }, 503);
  let d;
  try { d = await request.json(); } catch { return jsonResp({ ok: false, error: "bad_json" }, 400); }
  if (d.website) return jsonResp({ ok: true }); // honeypot: bots fill the hidden field
  const name = clean(d.name, 120), email = clean(d.email, 200), msg = clean(d.msg, 5000);
  const type = clean(d.type, 80), org = clean(d.org, 200), role = clean(d.role, 200), product = clean(d.product, 200), lang = clean(d.lang, 5);
  if (!name || !msg || !/^[^\s@<>,;"]+@[^\s@<>,;"]+\.[^\s@<>,;"]+$/.test(email)) return jsonResp({ ok: false, error: "invalid" }, 400);
  const lines = [
    `النوع: ${type}`, `الاسم: ${name}`, `الجهة: ${org}`, `البريد: ${email}`,
    role ? `الصفة: ${role}` : "", product ? `المنتج: ${product}` : "", `لغة الصفحة: ${lang || "ar"}`, "", msg,
  ].filter((l, i) => l !== "" || i === 7);
  const body = b64utf8(lines.join("\n")).replace(/.{1,76}/g, "$&\r\n");
  const to = env.CONTACT_TO || CONTACT_TO_FALLBACK;
  const raw = [
    `From: ${mimeWord("موقع قرينة")} <${CONTACT_FROM}>`,
    `To: <${to}>`,
    `Reply-To: <${email}>`,
    `Subject: ${mimeWord(`تواصل من الموقع: ${type || "رسالة"} — ${name}`)}`,
    `Date: ${new Date().toUTCString()}`,
    `Message-ID: <${crypto.randomUUID()}@qarinaai.com>`,
    "MIME-Version: 1.0",
    "Content-Type: text/plain; charset=UTF-8",
    "Content-Transfer-Encoding: base64",
    "",
    body,
  ].join("\r\n");
  try {
    await env.SEND_EMAIL.send(new EmailMessage(CONTACT_FROM, to, raw));
    return jsonResp({ ok: true });
  } catch (e) {
    console.error("contact send failed", String(e && e.message || e));
    return jsonResp({ ok: false, error: "send_failed" }, 502);
  }
}

// ---- Nuskha reports/contributions: email each new inbox item to the owner (same Email Routing binding) ----
const INBOX_TYPE_LABELS = {
  text: "النص يختلف عن المصدر الرسمي", current: "النص ليس الساري بعد التعديل", link: "رابط لائحة أو قرار خاطئ",
  judgment: "حكم قضائي / ربط حكم", regulation: "لائحة أو قرار ناقص", correction: "تصحيح", idea: "فكرة أو ملاحظة", other: "غير ذلك",
};
async function mailInboxItem(env, kind, id, data) {
  if (!env.SEND_EMAIL) return;
  try {
    const what = kind === "report" ? "بلاغ خطأ" : "مساهمة";
    const site = `https://${env.NUSKHA_HOST || "nuskha.qarinaai.com"}`;
    const L = [`${what} رقم #${id} — منصة الأنظمة السعودية`, ""];
    if (data.type) L.push(`النوع: ${INBOX_TYPE_LABELS[data.type] || data.type}`);
    if (data.law) L.push(`الموضع: ${site}/law/${data.law}${data.num ? "/" + data.num : ""}`);
    else if (data.page) L.push(`الصفحة: ${String(data.page).startsWith("/") ? site + data.page : data.page}`);
    const det = String(data.details || data.text || "").trim();
    if (det) L.push("", "التفاصيل:", det);
    if (data.source) L.push("", `رابط المصدر: ${data.source}`);
    if (data.file && typeof data.file === "object") L.push(`مرفق: ${data.file.name || ""} (${data.file.bytes || 0} بايت)`);
    if (data.name) L.push(`الاسم: ${data.name}${data.credit ? " (يوافق على ذكر اسمه)" : ""}`);
    if (data.email) L.push(`البريد: ${data.email}`);
    L.push("", `صندوق الوارد: ${site}/admin/inbox`);
    const to = env.CONTACT_TO || CONTACT_TO_FALLBACK;
    const reply = /^[^\s@<>,;"]+@[^\s@<>,;"]+\.[^\s@<>,;"]+$/.test(String(data.email || "")) ? `Reply-To: <${data.email}>` : "";
    const raw = [
      `From: ${mimeWord("الأنظمة السعودية")} <${CONTACT_FROM}>`, `To: <${to}>`, reply,
      `Subject: ${mimeWord(`[الأنظمة السعودية] ${what} #${id}`)}`,
      `Date: ${new Date().toUTCString()}`, `Message-ID: <${crypto.randomUUID()}@qarinaai.com>`,
      "MIME-Version: 1.0", "Content-Type: text/plain; charset=UTF-8", "Content-Transfer-Encoding: base64", "",
      b64utf8(L.join("\n")).replace(/.{1,76}/g, "$&\r\n"),
    ].filter((x) => x !== "" || true).filter((x, i, arr) => !(x === "" && i < arr.indexOf("Content-Transfer-Encoding: base64"))).join("\r\n");
    await env.SEND_EMAIL.send(new EmailMessage(CONTACT_FROM, to, raw));
  } catch (e) {
    console.error("inbox mail failed", String(e && e.message || e));
  }
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const host = url.hostname.toLowerCase();
    const rootDomain = (env.ROOT_DOMAIN || "qarinaai.com").toLowerCase();
    const nuskhaHost = (env.NUSKHA_HOST || `nuskha.${rootDomain}`).toLowerCase();
    const mudawalaHost = (env.MUDAWALA_HOST || `mudawala.${rootDomain}`).toLowerCase();

    // Internal APIs (R2 DB snapshots + D1 inbox/reviews) work on any bound host
    if (url.pathname.startsWith("/internal/")) {
      return handleInternal(request, env, url);
    }

    // 1. Root domain (qarinaai.com / www.qarinaai.com) -> Qarina Hub (or proxy when QARINA_ORIGIN is live)
    if (host === rootDomain || host === `www.${rootDomain}`) {
      if (env.QARINA_ORIGIN) {
        return fetchOrigin(env.QARINA_ORIGIN, request, null, 8000);
      }
      if (url.pathname === "/api/contact") {
        return handleContact(request, env);
      }
      // Qarina company website (static files from D:\qarina\site-deploy\site)
      if (env.ASSETS) {
        return env.ASSETS.fetch(request);
      }
      return renderQarinaHub(nuskhaHost, mudawalaHost);
    }

    // 2. Mudawala (mudawala.qarinaai.com) -> Coming soon (or proxy when MUDAWALA_ORIGIN is live)
    if (host === mudawalaHost) {
      if (env.MUDAWALA_ORIGIN) {
        return fetchOrigin(env.MUDAWALA_ORIGIN, request, null, 8000);
      }
      return renderMudawalaComingSoon(nuskhaHost, rootDomain);
    }

    // 3. Alias laws.qarinaai.com -> 301 canonical redirect to nuskha.qarinaai.com
    if (host === `laws.${rootDomain}`) {
      return Response.redirect(`https://${nuskhaHost}${url.pathname}${url.search}`, 301);
    }

    // 4. Nuskha (nuskha.qarinaai.com or *.workers.dev): Edge Cache + Railway->Render Failover
    const canCache = request.method === "GET" && isCacheableGet(url);
    const cache = caches.default;
    const cacheKey = canCache ? new Request(url.toString(), { method: "GET" }) : null;

    if (cacheKey) {
      const cached = await cache.match(cacheKey);
      if (cached) {
        const hit = new Response(cached.body, cached);
        hit.headers.set("x-qarina-cache", "HIT");
        return hit;
      }
    }

    let bodyBuffer = null;
    if (request.method !== "GET" && request.method !== "HEAD") {
      const contentLen = parseInt(request.headers.get("content-length") || "0", 10);
      if (!contentLen || contentLen <= 2 * 1024 * 1024) {
        bodyBuffer = await request.arrayBuffer();
      }
    }

    const isMcp = url.pathname.startsWith("/mcp");
    const timeoutMs = parseInt(isMcp ? env.MCP_TIMEOUT_MS || "10000" : env.PRIMARY_TIMEOUT_MS || "4500", 10);
    const primary = env.PRIMARY_ORIGIN;
    const standby = env.STANDBY_ORIGIN;

    let originName = "railway";
    let upstream = null;
    let primaryError = null;

    if (primary) {
      try {
        const resp = await fetchOrigin(primary, request, bodyBuffer, timeoutMs);
        if (resp.status < 500 || resp.status === 501) {
          upstream = resp;
        } else {
          primaryError = `http_${resp.status}`;
        }
      } catch (err) {
        primaryError = String(err?.message || err);
      }
    }

    if (!upstream && standby) {
      originName = "render-failover";
      try {
        upstream = await fetchOrigin(standby, request, bodyBuffer, Math.max(timeoutMs, 10000));
      } catch (err) {
        console.error(JSON.stringify({ event: "both_origins_failed", primaryError, standbyError: String(err) }));
        return new Response("الخدمة تواجه ضغطًا مؤقتًا، يُرجى إعادة المحاولة بعد لحظات.", {
          status: 503,
          headers: { "content-type": "text/plain; charset=utf-8", "retry-after": "15" },
        });
      }
    }

    if (!upstream) {
      return new Response("Origin not configured", { status: 502 });
    }

    const outHeaders = new Headers(upstream.headers);
    outHeaders.set("x-qarina-origin", originName);
    if (primaryError) outHeaders.set("x-qarina-failover-reason", primaryError);

    if (canCache && upstream.status === 200) {
      const ttl = cacheTtlFor(url.pathname);
      outHeaders.set("cache-control", `public, max-age=120, s-maxage=${ttl}, stale-while-revalidate=86400`);
      outHeaders.set("x-qarina-cache", "MISS");
      const [bodyForClient, bodyForCache] = upstream.body ? upstream.body.tee() : [null, null];
      const clientResp = new Response(bodyForClient, { status: upstream.status, statusText: upstream.statusText, headers: outHeaders });
      const cacheResp = new Response(bodyForCache, { status: upstream.status, statusText: upstream.statusText, headers: outHeaders });
      ctx.waitUntil(cache.put(cacheKey, cacheResp));
      return clientResp;
    }

    return new Response(upstream.body, {
      status: upstream.status,
      statusText: upstream.statusText,
      headers: outHeaders,
    });
  },
};
