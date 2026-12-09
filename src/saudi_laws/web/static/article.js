(function () {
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
  if (idx && idx.scrollIntoView) { var ol = document.getElementById('artindex'); ol.scrollTop = idx.offsetTop - ol.offsetTop - 120; }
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
