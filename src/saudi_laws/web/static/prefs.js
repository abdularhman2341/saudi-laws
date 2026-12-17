// تفضيلات القارئ: تُحفظ في جهازه فقط (localStorage)، ولا تُرسل إلى الخادم.
(function () {
  var KEYS = ['ts', 'recent', 'mine', 'theme'], MAX = 8;
  function get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  function recent() { try { return JSON.parse(get('recent')) || []; } catch (e) { return []; } }

  // سجّل الزيارة: آخر مادة قُرئت من كل نظام
  var v = document.getElementById('visit');
  if (v) {
    var url = v.getAttribute('data-url'), base = url.split('/').slice(0, 3).join('/');
    var list = recent().filter(function (x) { return x.u.split('/').slice(0, 3).join('/') !== base; });
    list.unshift({ t: v.getAttribute('data-title'), u: url, s: v.getAttribute('data-sub') || '' });
    set('recent', JSON.stringify(list.slice(0, MAX)));
  }

  // الرئيسية: «تابع من حيث وقفت»
  var box = document.getElementById('recent'), ul = document.getElementById('reclist');
  function render() {
    if (!box) return;
    var items = recent();
    ul.textContent = '';
    items.forEach(function (x) {
      var li = document.createElement('li'), a = document.createElement('a');
      a.href = x.u; a.textContent = x.t;
      if (x.s) { var s = document.createElement('small'); s.textContent = x.s; a.appendChild(s); }
      li.appendChild(a); ul.appendChild(li);
    });
    box.hidden = !items.length;
  }
  render();
  var rc = document.getElementById('recclear');
  if (rc) rc.addEventListener('click', function () { try { localStorage.removeItem('recent'); } catch (e) {} render(); paintForget(); });

  // أنظمتي: الأنظمة التي يختارها القارئ لتظهر في الرئيسية
  function mine() { try { return JSON.parse(get('mine')) || []; } catch (e) { return []; } }
  function digits(n) { return String(n).replace(/[0-9]/g, function (d) { return '٠١٢٣٤٥٦٧٨٩'[d]; }); }
  function mawad(n) { n = +n; if (!n) return ''; if (n === 1) return 'مادة واحدة'; if (n === 2) return 'مادتان'; return digits(n) + (n <= 10 ? ' مواد' : ' مادة'); }
  var pins = document.querySelectorAll('[data-pin]');
  function paintPins() {
    var have = mine().map(function (x) { return x.s; });
    Array.prototype.forEach.call(pins, function (b) {
      var on = have.indexOf(b.getAttribute('data-slug')) >= 0;
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      b.querySelector('span').textContent = on ? 'في أنظمتي (اضغط للإزالة)' : 'أضف إلى أنظمتي';
      b.hidden = false;
    });
  }
  Array.prototype.forEach.call(pins, function (b) {
    b.addEventListener('click', function () {
      var slug = b.getAttribute('data-slug'), list = mine(), i = -1;
      list.forEach(function (x, j) { if (x.s === slug) i = j; });
      if (i >= 0) list.splice(i, 1);
      else list.push({ s: slug, t: b.getAttribute('data-title'), n: b.getAttribute('data-n') || '' });
      set('mine', JSON.stringify(list)); paintPins(); paintForget();
    });
  });
  paintPins();
  var ml = document.getElementById('minelist'), me = document.getElementById('mineempty');
  function renderMine() {
    if (!ml) return;
    var items = mine();
    ml.textContent = '';
    items.forEach(function (x) {
      var li = document.createElement('li'), a = document.createElement('a'), b = document.createElement('b'), m = document.createElement('span');
      a.href = '/law/' + encodeURIComponent(x.s); b.textContent = x.t; m.className = 'meta'; m.textContent = mawad(x.n);
      a.appendChild(b); a.appendChild(m);
      var rm = document.createElement('button');
      rm.type = 'button'; rm.className = 'unpin'; rm.setAttribute('aria-label', 'أزل ' + x.t + ' من أنظمتي');
      rm.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';
      rm.addEventListener('click', function () { set('mine', JSON.stringify(mine().filter(function (y) { return y.s !== x.s; }))); renderMine(); paintForget(); });
      li.appendChild(a); li.appendChild(rm); ml.appendChild(li);
    });
    ml.hidden = !items.length; me.hidden = !!items.length;
    var sec = document.getElementById('mine'); if (sec && sec.hasAttribute('data-auto')) sec.hidden = !items.length;
  }
  renderMine();

  // الوضع الليلي: يتبع الجهاز حتى يختار القارئ
  var tb = document.getElementById('themebtn'), root = document.documentElement;
  function isDark() { var t = root.getAttribute('data-theme'); return t ? t === 'dark' : !!(window.matchMedia && matchMedia('(prefers-color-scheme: dark)').matches); }
  function paintTheme() { if (!tb) return; var d = isDark(); tb.setAttribute('aria-pressed', d ? 'true' : 'false'); tb.title = d ? 'الوضع النهاري' : 'الوضع الليلي'; tb.setAttribute('aria-label', tb.title); }
  paintTheme();
  if (tb) tb.addEventListener('click', function () { var t = isDark() ? 'light' : 'dark'; root.setAttribute('data-theme', t); set('theme', t); paintTheme(); paintForget(); });
  document.addEventListener('prefs-cleared', function () { root.removeAttribute('data-theme'); paintTheme(); });

  // التذييل: امسح كل ما يحفظه هذا الجهاز
  var fg = document.getElementById('forget'), msg = document.querySelector('.forgot');
  function has() { return KEYS.some(function (k) { return get(k) !== null; }); }
  function paintForget() { if (fg) fg.hidden = !has(); }
  paintForget();
  if (fg) fg.addEventListener('click', function () {
    KEYS.forEach(function (k) { try { localStorage.removeItem(k); } catch (e) {} });
    document.documentElement.style.removeProperty('--ts');
    document.dispatchEvent(new Event('prefs-cleared'));
    render(); renderMine(); paintPins(); paintForget();
    if (msg) msg.textContent = 'مُسح. لم يعد هذا الجهاز يحفظ حجم الخط ولا ما قرأته ولا أنظمتك.';
  });
})();
// زر «اطبع أو احفظ PDF» في صفحات المادة والنظام
document.addEventListener('click', function (e) { if (e.target.closest && e.target.closest('[data-print]')) window.print(); });

// اختصار لوحة المفاتيح «/» للانتقال فورًا إلى حقل البحث
document.addEventListener('keydown', function (e) {
  if (e.key !== '/' || e.metaKey || e.ctrlKey || e.altKey) return;
  var tag = (document.activeElement && document.activeElement.tagName) || '';
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || (document.activeElement && document.activeElement.isContentEditable)) return;
  var q = document.getElementById('hq') || document.getElementById('q') || document.getElementById('lq');
  if (!q) return;
  e.preventDefault();
  q.focus();
  if (q.select) q.select();
});

// زر العودة إلى الأعلى في الصفحات الطويلة
(function () {
  var btn = document.getElementById('totop');
  if (!btn) return;
  function check() { btn.hidden = (window.scrollY || document.documentElement.scrollTop || 0) < 600; }
  window.addEventListener('scroll', check, { passive: true });
  check();
  btn.addEventListener('click', function () { window.scrollTo({ top: 0, behavior: 'smooth' }); });
})();
