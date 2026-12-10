// صفحة الحكم: نسخ النص كاملًا مع بيانات الحكم ومصدره، والطباعة (أو الحفظ PDF من نافذة الطباعة)
(function () {
  var btn = document.getElementById('jcopybtn'), src = document.getElementById('jcopy'), s = document.getElementById('jcopied');
  var pr = document.getElementById('jprint');
  if (pr) pr.addEventListener('click', function () { window.print(); });
  if (!btn || !src) return;
  function ok() { s.textContent = 'نُسخ نص الحكم مع مصدره.'; setTimeout(function () { s.textContent = ''; }, 3000); }
  function fail() { s.textContent = 'تعذّر النسخ. نزّل الحكم ملفًا نصيًا بدلًا من ذلك.'; }
  btn.addEventListener('click', function () {
    var t = src.value.replace(/[​-‏‪-‮⁦-⁩﻿]/g, '');
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(t).then(ok, fail);
    else { var ta = document.createElement('textarea'); ta.value = t; document.body.appendChild(ta); ta.select(); try { document.execCommand('copy'); ok(); } catch (e) { fail(); } ta.remove(); }
  });
})();
