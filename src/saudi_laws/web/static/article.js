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
    var list = document.getElementById('artindex'), on = null;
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
  var lst = document.getElementById('artindex');
  if (idx && lst && lst.scrollHeight > lst.clientHeight) lst.scrollTop = idx.offsetTop - lst.clientHeight / 3;
  var btn = document.getElementById('copy');
  if (!btn) return;
  btn.addEventListener('click', function () {
    var el = document.getElementById(cur === 'cur' ? 'art-cur' : 'art-orig');
    var body = [].map.call(el.querySelectorAll('p'), function (p) { return p.innerText.trim(); }).join('\n');
    var label = cur === 'cur' ? '' : ' (النص الأصلي قبل التعديل)';
    var t = btn.dataset.law + '، ' + btn.dataset.label + label + '\n\n' + body +
      '\n\nالمصدر: ' + btn.dataset.srcname + (btn.dataset.src ? '\n' + btn.dataset.src : '') +
      '\nمن منصة الأنظمة السعودية: ' + location.href + '\nللاطلاع وليس استشارة قانونية.';
    var s = document.getElementById('copied');
    function ok() { s.textContent = 'نُسخ النص مع مصدره.'; setTimeout(function () { s.textContent = ''; }, 2500); }
    function fail() { s.textContent = 'تعذّر النسخ. حدّد النص وانسخه يدويًا.'; }
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(t).then(ok, fail);
    else { var ta = document.createElement('textarea'); ta.value = t; document.body.appendChild(ta); ta.select(); try { document.execCommand('copy'); ok(); } catch (e) { fail(); } ta.remove(); }
  });
})();
