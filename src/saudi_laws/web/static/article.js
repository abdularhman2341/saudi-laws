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
  document.addEventListener('prefs-cleared', function () { tsCur = 1; paint(); });
    });
  });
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
  document.querySelectorAll('.vswitch .v').forEach(function (b) {
    b.addEventListener('click', function () {
      cur = b.dataset.v;
      document.querySelectorAll('.vswitch .v').forEach(function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); });
      document.getElementById('art-cur').hidden = cur !== 'cur';
      document.getElementById('art-orig').hidden = cur !== 'orig';
      if (st) st.textContent = st.dataset[cur];
      document.getElementById('copy').textContent = cur === 'cur' ? 'انسخ النص مع مصدره' : 'انسخ النص الأصلي مع مصدره';
    });
  });
  var idx = document.querySelector('#artindex [aria-current="true"]');
  var lst = document.querySelector('.lnpanel');
  if (idx && lst && lst.scrollHeight > lst.clientHeight) lst.scrollTop = idx.offsetTop - lst.offsetTop - lst.clientHeight / 3;
  var btn = document.getElementById('copy');
  if (!btn) return;
  // نسخ للمذكرات: المادة ونصها بين قوسين ومصدر قصير، بلا روابط ولا علامات اتجاه خفية ولا حواشي الصفحة
  function clean(x) {
    return x.replace(/[​-‏‪-‮⁦-⁩﻿]/g, '').replace(/[ \t ]+/g, ' ').trim();
  }
  btn.addEventListener('click', function () {
    var el = document.getElementById(cur === 'cur' ? 'art-cur' : 'art-orig');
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
