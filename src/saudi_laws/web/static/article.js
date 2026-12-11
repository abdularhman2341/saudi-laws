(function () {
  // حجم الخط
  var steps = [0.85, 1, 1.15, 1.3, 1.5], root = document.documentElement;
  var tsCur = parseFloat(getComputedStyle(root).getPropertyValue('--ts')) || 1;
  var ar = function (n) { return String(n).replace(/\d/g, function (d) { return '٠١٢٣٤٥٦٧٨٩'[d]; }); };
  function paint() {
    var i = steps.indexOf(tsCur);
    document.querySelectorAll('.tsize').forEach(function (g) {
      g.querySelector('.tsval').textContent = ar(Math.round(tsCur * 100)) + '٪';
      g.querySelector('[data-ts="-1"]').disabled = i <= 0;
      g.querySelector('[data-ts="1"]').disabled = i >= steps.length - 1;
    });
  }
  if (steps.indexOf(tsCur) < 0) tsCur = 1;
  document.querySelectorAll('.tsb').forEach(function (b) {
    b.addEventListener('click', function () {
      var i = steps.indexOf(tsCur) + parseInt(b.getAttribute('data-ts'), 10);
      if (i < 0 || i >= steps.length) return;
      tsCur = steps[i]; root.style.setProperty('--ts', tsCur);
      try { localStorage.setItem('ts', tsCur); } catch (e) {}
      paint();
    });
  });
  document.addEventListener('prefs-cleared', function () { tsCur = 1; paint(); });
  paint();

  var tg = document.querySelector('.lntoggle'), nav = document.querySelector('.lawnav');
  if (tg && nav) tg.addEventListener('click', function () {
    var open = nav.classList.toggle('open');
    tg.setAttribute('aria-expanded', open ? 'true' : 'false');
    tg.textContent = open ? 'إغلاق' : 'الفهرس';
  });
  // صفحة النظام: الفهرس يتبع المادة المقروءة، والضغط على مادة يغلق الفهرس في الجوال
  var arts = document.querySelectorAll('.fulltext .art');
  if (nav && arts.length && 'IntersectionObserver' in window) {
    var links = {}; nav.querySelectorAll('#artindex a[href^="#a-"]').forEach(function (l) { links[l.getAttribute('href').slice(1)] = l; });
    var list = document.querySelector('.lnpanel'), on = null;
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        if (!e.isIntersecting) return;
        var l = links[e.target.id]; if (!l || l === on) return;
        if (on) on.removeAttribute('aria-current');
        l.setAttribute('aria-current', 'true'); on = l;
        if (list && list.scrollHeight > list.clientHeight) {
          var y = l.offsetTop - list.clientHeight / 3;
          if (Math.abs(list.scrollTop - y) > list.clientHeight / 3) list.scrollTop = y;
        }
      });
    }, { rootMargin: '-15% 0px -75% 0px' });
    arts.forEach(function (a) { io.observe(a); });
    nav.addEventListener('click', function (e) {
      if (e.target.closest('a[href^="#a-"]') && nav.classList.contains('open')) tg.click();
    });
  }
  var cur = 'cur';
  var st = document.getElementById('state');
  var diffEl = document.getElementById('art-diff');
  document.querySelectorAll('.vswitch .v').forEach(function (b) {
    b.addEventListener('click', function () {
      cur = b.dataset.v;
      document.querySelectorAll('.vswitch .v').forEach(function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); });
      document.getElementById('art-cur').hidden = cur !== 'cur';
      var origEl = document.getElementById('art-orig');
      if (origEl) origEl.hidden = cur !== 'orig';
      if (diffEl) diffEl.hidden = cur !== 'diff';
      if (st && st.dataset[cur]) st.textContent = st.dataset[cur];
      var copyBtn = document.getElementById('copy');
      if (copyBtn) {
        var spanText = cur === 'orig' ? 'انسخ النص الأصلي مع مصدره' : 'انسخ النص مع مصدره';
        var svg = copyBtn.querySelector('svg');
        copyBtn.textContent = '';
        if (svg) copyBtn.appendChild(svg);
        copyBtn.appendChild(document.createTextNode(spanText));
      }
    });
  });
  var idx = document.querySelector('#artindex [aria-current="true"]');
  var lst = document.querySelector('.lnpanel');
  if (idx && lst && lst.scrollHeight > lst.clientHeight) lst.scrollTop = idx.offsetTop - lst.offsetTop - lst.clientHeight / 3;

  // نسخ رابط المادة (صفحة المادة)
  var copyLink = document.getElementById('copylink');
  if (copyLink) {
    copyLink.addEventListener('click', function () {
      var url = window.location.href.split('#')[0];
      var s = document.getElementById('copied');
      function ok() { if (s) { s.textContent = 'نُسخ رابط المادة.'; setTimeout(function () { s.textContent = ''; }, 2400); } }
      if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(url).then(ok);
      else { var ta = document.createElement('textarea'); ta.value = url; document.body.appendChild(ta); ta.select(); try { document.execCommand('copy'); ok(); } catch (e) {} ta.remove(); }
    });
  }

  // نسخ مادة منفردة من عرض النظام كاملًا
  var fullList = document.getElementById('idx');
  if (fullList) {
    fullList.addEventListener('click', function (e) {
      var b = e.target.closest && e.target.closest('[data-artcopy]');
      if (!b) return;
      var li = b.closest('li.art');
      if (!li) return;
      var ps = [].map.call(li.querySelectorAll('.text p'), function (p) { return (p.textContent || '').replace(/\s+/g, ' ').trim(); }).filter(Boolean);
      var txt = b.getAttribute('data-label') + ' من ' + (fullList.getAttribute('data-lawtitle') || '') + ':\n«' + ps.join('\n') + '»\n(المصدر: ' + (fullList.getAttribute('data-srcname') || '') + '.)';
      function done() { var old = b.textContent; b.textContent = 'تم النسخ ✓'; b.classList.add('ok'); setTimeout(function () { b.textContent = old; b.classList.remove('ok'); }, 1800); }
      if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(txt).then(done);
      else { var ta = document.createElement('textarea'); ta.value = txt; document.body.appendChild(ta); ta.select(); try { document.execCommand('copy'); done(); } catch (err) {} ta.remove(); }
    });
  }

  // التنقل بين المادة السابقة والتالية بلوحة المفاتيح (يمين = السابقة، يسار = التالية)
  var prevLink = document.querySelector('.endpager a[rel="prev"]'), nextLink = document.querySelector('.endpager a[rel="next"]');
  if (prevLink || nextLink) {
    document.addEventListener('keydown', function (e) {
      if (e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return;
      var tag = (document.activeElement && document.activeElement.tagName) || '';
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if (e.key === 'ArrowLeft' && nextLink) window.location.href = nextLink.href;
      else if (e.key === 'ArrowRight' && prevLink) window.location.href = prevLink.href;
    });
  }

  var btn = document.getElementById('copy');
  if (!btn) return;
  // نسخ للمذكرات: المادة ونصها بين قوسين ومصدر قصير، بلا روابط ولا علامات اتجاه خفية ولا حواشي الصفحة
  function clean(x) {
    return x.replace(/[​-‏‪-‮⁦-⁩﻿]/g, '').replace(/[ \t ]+/g, ' ').trim();
  }
  btn.addEventListener('click', function () {
    var el = document.getElementById(cur === 'orig' ? 'art-orig' : 'art-cur');
    var ps = [].map.call(el.querySelectorAll('p'), function (p) {
      var c = p.cloneNode(true); c.querySelectorAll('.am').forEach(function (n) { n.remove(); });
      return clean(c.textContent);
    }).filter(Boolean);
    var head = btn.dataset.label + ' من ' + btn.dataset.law + (cur === 'cur' ? '' : ' (النص الأصلي قبل التعديل)') + ':';
    var src = 'المصدر: ' + btn.dataset.srcname + (cur === 'cur' && btn.dataset.year ? '، النص بعد تعديل ' + btn.dataset.year + ' هـ' : '') + '.';
    var t = head + '\n«' + ps.join('\n') + '»\n(' + src + ')';
    var esc = function (x) { return x.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); };
    var html = '<div dir="rtl" style="direction:rtl;text-align:justify">' + '<p dir="rtl"><b>' + esc(head) + '</b></p>' +
      ps.map(function (x, i) { return '<p dir="rtl">' + (i === 0 ? '«' : '') + esc(x) + (i === ps.length - 1 ? '»' : '') + '</p>'; }).join('') +
      '<p dir="rtl">(' + esc(src) + ')</p></div>';
    var s = document.getElementById('copied');
    function ok() { s.textContent = 'نُسخ النص مع مصدره.'; setTimeout(function () { s.textContent = ''; }, 2500); }
    function fail() { s.textContent = 'تعذّر النسخ. حدّد النص وانسخه يدويًا.'; }
    if (navigator.clipboard && window.isSecureContext && window.ClipboardItem) {
      navigator.clipboard.write([new ClipboardItem({ 'text/plain': new Blob([t], { type: 'text/plain' }), 'text/html': new Blob([html], { type: 'text/html' }) })])
        .then(ok, function () { navigator.clipboard.writeText(t).then(ok, fail); });
    } else if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(t).then(ok, fail);
    else { var ta = document.createElement('textarea'); ta.value = t; document.body.appendChild(ta); ta.select(); try { document.execCommand('copy'); ok(); } catch (e) { fail(); } ta.remove(); }
  });
})();
