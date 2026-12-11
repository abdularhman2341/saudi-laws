// صفحة الحكم: نسخ النص كاملًا، معاينة المواد المستشهد بها دون مغادرة الصفحة، البحث داخل الصك، حجم الخط، ووضع التركيز
(function () {
  var AR = '٠١٢٣٤٥٦٧٨٩';
  function ar(n) { return String(n).replace(/\d/g, function (d) { return AR[d]; }); }

  // 1. نسخ النص والطباعة
  var btn = document.getElementById('jcopybtn'), btnM = document.getElementById('jcopybtn-m');
  var src = document.getElementById('jcopy'), s = document.getElementById('jcopied');
  var pr = document.getElementById('jprint');
  if (pr) pr.addEventListener('click', function () { window.print(); });

  function copyStr(text, onOk, onFail) {
    var clean = (text || '').replace(/[\u200B-\u200F\u202A-\u202E\u2066-\u2069\uFEFF]/g, '');
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(clean).then(onOk, onFail);
    } else {
      var ta = document.createElement('textarea');
      ta.value = clean;
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand('copy'); onOk(); } catch (e) { onFail(); }
      ta.remove();
    }
  }

  function doCopyJudgment() {
    if (!src) return;
    function ok() {
      if (s) { s.textContent = 'نُسخ نص الحكم مع مصدره.'; setTimeout(function () { s.textContent = ''; }, 3000); }
      if (btnM) { var old = btnM.textContent; btnM.textContent = 'تم النسخ ✓'; setTimeout(function () { btnM.textContent = old; }, 2200); }
    }
    function fail() { if (s) s.textContent = 'تعذّر النسخ. نزّل الحكم ملفًا نصيًا بدلًا من ذلك.'; }
    copyStr(src.value, ok, fail);
  }
  if (btn) btn.addEventListener('click', doCopyJudgment);
  if (btnM) btnM.addEventListener('click', doCopyJudgment);

  // 2. حجم الخط (متزامن مع صفحات المواد)
  var steps = [0.85, 1, 1.15, 1.3, 1.5], root = document.documentElement;
  var tsCur = parseFloat(getComputedStyle(root).getPropertyValue('--ts')) || 1;
  if (steps.indexOf(tsCur) < 0) tsCur = 1;
  function paintTs() {
    var i = steps.indexOf(tsCur);
    document.querySelectorAll('.tsize').forEach(function (g) {
      var val = g.querySelector('.tsval'), dec = g.querySelector('[data-ts="-1"]'), inc = g.querySelector('[data-ts="1"]');
      if (val) val.textContent = ar(Math.round(tsCur * 100)) + '٪';
      if (dec) dec.disabled = i <= 0;
      if (inc) inc.disabled = i >= steps.length - 1;
    });
  }
  document.querySelectorAll('.tsb').forEach(function (b) {
    b.addEventListener('click', function () {
      var i = steps.indexOf(tsCur) + parseInt(b.getAttribute('data-ts'), 10);
      if (i < 0 || i >= steps.length) return;
      tsCur = steps[i];
      root.style.setProperty('--ts', tsCur);
      try { localStorage.setItem('ts', tsCur); } catch (e) {}
      paintTs();
    });
  });
  document.addEventListener('prefs-cleared', function () { tsCur = 1; paintTs(); });
  paintTs();

  // 3. وضع التركيز (سطح المكتب)
  var focusBtn = document.getElementById('jfocus'), layout = document.getElementById('jlayout');
  if (focusBtn && layout) {
    focusBtn.hidden = false;
    focusBtn.addEventListener('click', function () {
      var on = layout.classList.toggle('focused');
      focusBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
      focusBtn.textContent = on ? 'إظهار الجانبي' : 'تركيز';
    });
  }

  // 4. تمييز القسم النشط أثناء التمرير
  var jumpLinks = Array.prototype.slice.call(document.querySelectorAll('.jjump a[href^="#"]'));
  if (jumpLinks.length && 'IntersectionObserver' in window) {
    var byId = {};
    var targets = [];
    jumpLinks.forEach(function (a) {
      var id = a.getAttribute('href').slice(1);
      var el = document.getElementById(id);
      if (el) { byId[id] = a; targets.push(el); }
    });
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        var a = byId[entry.target.id];
        if (!a) return;
        jumpLinks.forEach(function (l) { l.removeAttribute('aria-current'); });
        a.setAttribute('aria-current', 'true');
      });
    }, { rootMargin: '-18% 0px -70% 0px' });
    targets.forEach(function (el) { io.observe(el); });
  }

  // 5. تنسيق خفيف لعلامات التجهيل (...) داخل فقرات النص (مع إبقاء النص الأصلي كما هو عند النسخ)
  var bodies = [document.getElementById('jbody'), document.getElementById('jappeal')].filter(Boolean);
  bodies.forEach(function (body) {
    var walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
    var nodes = [];
    while (walker.nextNode()) {
      var p = walker.currentNode.parentElement;
      if (p && p.tagName !== 'A' && p.tagName !== 'H3' && walker.currentNode.nodeValue.indexOf('(...)') >= 0) {
        nodes.push(walker.currentNode);
      }
    }
    nodes.forEach(function (node) {
      var parts = node.nodeValue.split('(...)');
      if (parts.length < 2) return;
      var frag = document.createDocumentFragment();
      parts.forEach(function (part, idx) {
        if (part) frag.appendChild(document.createTextNode(part));
        if (idx < parts.length - 1) {
          var sp = document.createElement('span');
          sp.className = 'jredact';
          sp.title = 'بيان محجوب في المصدر';
          sp.textContent = '(...)';
          frag.appendChild(sp);
        }
      });
      node.parentNode.replaceChild(frag, node);
    });
  });

  // 6. البحث داخل نص الصك
  var findBox = document.getElementById('jfindbox'), findInp = document.getElementById('jfind');
  var findN = document.getElementById('jfindn'), findPrev = document.getElementById('jfindprev'), findNext = document.getElementById('jfindnext');
  var hits = [], hitIdx = -1;
  if (findBox && findInp && bodies.length) {
    findBox.hidden = false;
    function clearMarks() {
      bodies.forEach(function (b) {
        b.querySelectorAll('mark.jhit').forEach(function (m) {
          var parent = m.parentNode;
          parent.replaceChild(document.createTextNode(m.textContent), m);
          parent.normalize();
        });
      });
      hits = []; hitIdx = -1;
    }
    function focusHit(i) {
      if (!hits.length) return;
      hits.forEach(function (m) { m.classList.remove('cur'); });
      hitIdx = (i + hits.length) % hits.length;
      hits[hitIdx].classList.add('cur');
      hits[hitIdx].scrollIntoView({ behavior: 'smooth', block: 'center' });
      findN.textContent = ar(hitIdx + 1) + '/' + ar(hits.length);
    }
    function runFind() {
      clearMarks();
      var q = findInp.value.trim();
      if (q.length < 2) {
        findN.textContent = '';
        findPrev.hidden = findNext.hidden = true;
        return;
      }
      var esc = q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      var re = new RegExp(esc, 'gi');
      bodies.forEach(function (b) {
        var walker = document.createTreeWalker(b, NodeFilter.SHOW_TEXT);
        var tnodes = [];
        while (walker.nextNode()) {
          var par = walker.currentNode.parentElement;
          if (par && !par.classList.contains('jredact') && par.tagName !== 'H3') tnodes.push(walker.currentNode);
        }
        tnodes.forEach(function (tn) {
          var val = tn.nodeValue;
          if (!re.test(val)) return;
          re.lastIndex = 0;
          var frag = document.createDocumentFragment(), last = 0, m;
          while ((m = re.exec(val)) !== null) {
            if (m.index > last) frag.appendChild(document.createTextNode(val.slice(last, m.index)));
            var mk = document.createElement('mark');
            mk.className = 'jhit';
            mk.textContent = m[0];
            frag.appendChild(mk);
            hits.push(mk);
            last = re.lastIndex;
          }
          if (last < val.length) frag.appendChild(document.createTextNode(val.slice(last)));
          tn.parentNode.replaceChild(frag, tn);
        });
      });
      if (hits.length) {
        findPrev.hidden = findNext.hidden = false;
        focusHit(0);
      } else {
        findN.textContent = '٠';
        findPrev.hidden = findNext.hidden = true;
      }
    }
    var timer = null;
    findInp.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(runFind, 160); });
    findInp.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && hits.length) { e.preventDefault(); focusHit(hitIdx + (e.shiftKey ? -1 : 1)); }
    });
    findNext.addEventListener('click', function () { focusHit(hitIdx + 1); });
    findPrev.addEventListener('click', function () { focusHit(hitIdx - 1); });
  }

  // 7. معاينة نص المادة المستشهد بها دون مغادرة صفحة الحكم
  var dlg = document.getElementById('artdlg');
  var dlgLaw = document.getElementById('artdlg-law'), dlgTitle = document.getElementById('artdlg-title');
  var dlgMeta = document.getElementById('artdlg-meta'), dlgText = document.getElementById('artdlg-text');
  var dlgLink = document.getElementById('artdlg-link'), dlgCopy = document.getElementById('artdlg-copy');
  var dlgCopied = document.getElementById('artdlg-copied'), dlgClose = document.getElementById('artdlg-close');
  var cache = {}, currentArt = null;

  function renderArticle(data) {
    currentArt = data;
    dlgLaw.textContent = data.law_title || '';
    dlgTitle.textContent = data.label || '';
    var pillCls = data.status === 'repealed' ? 'pill rep' : (data.status === 'amended' ? 'pill am' : 'pill');
    var note = data.auto_merged ? ' · دُمج التعديل آليًا ولم يراجعه أحد بعد' : (data.needs_review ? ' · عُدّلت المادة ولم يُدمج تعديلها آليًا (راجع الصفحة الكاملة)' : '');
    dlgMeta.innerHTML = '<span class="' + pillCls + '">' + (data.status_label || 'سارية') + '</span> <span class="muted">المصدر: ' + (data.source_name || '') + note + '</span>';
    dlgText.textContent = '';
    (data.paragraphs || []).forEach(function (para) {
      var p = document.createElement('p');
      p.textContent = para;
      dlgText.appendChild(p);
    });
    dlgLink.href = data.url || '#';
    dlgCopied.textContent = '';
  }

  function openArticlePreview(href) {
    if (!dlg || typeof dlg.showModal !== 'function') return false;
    var m = href.match(/^\/law\/([^\/?#]+)\/([^\/?#]+)/);
    if (!m) return false;
    var key = m[1] + '/' + m[2];
    dlgLink.href = href;
    dlgCopied.textContent = '';
    if (cache[key]) {
      renderArticle(cache[key]);
      dlg.showModal();
      return true;
    }
    dlgLaw.textContent = 'جارٍ تحميل نص المادة…';
    dlgTitle.textContent = '';
    dlgMeta.textContent = '';
    dlgText.textContent = '';
    currentArt = null;
    dlg.showModal();
    fetch('/api/article/' + key, { headers: { Accept: 'application/json' } })
      .then(function (r) { if (!r.ok) throw new Error('err'); return r.json(); })
      .then(function (data) { cache[key] = data; renderArticle(data); })
      .catch(function () {
        dlgLaw.textContent = 'تعذّر تحميل المعاينة السريعة';
        dlgText.textContent = 'اضغط «افتح المادة كاملة» لقراءة المادة في صفحتها.';
      });
    return true;
  }

  if (dlg && typeof dlg.showModal === 'function') {
    document.addEventListener('click', function (e) {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
      var a = e.target.closest && e.target.closest('.text a.cite, .citelist a.citeitem');
      if (!a) return;
      var href = a.getAttribute('href') || '';
      if (openArticlePreview(href)) e.preventDefault();
    });
    if (dlgClose) dlgClose.addEventListener('click', function () { dlg.close(); });
    dlg.addEventListener('click', function (e) { if (e.target === dlg) dlg.close(); });
    if (dlgCopy) dlgCopy.addEventListener('click', function () {
      if (!currentArt) return;
      var txt = currentArt.label + ' من ' + currentArt.law_title + ':\n«' + (currentArt.paragraphs || []).join('\n') + '»\n(المصدر: ' + currentArt.source_name + ')';
      copyStr(txt, function () {
        dlgCopied.textContent = 'نُسخ نص المادة.';
        setTimeout(function () { dlgCopied.textContent = ''; }, 2400);
      }, function () {
        dlgCopied.textContent = 'تعذّر النسخ.';
      });
    });
  }
})();
