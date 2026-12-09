// تفضيلات القارئ: تُحفظ في جهازه فقط (localStorage)، ولا تُرسل إلى الخادم.
(function () {
  var KEYS = ['ts', 'recent'], MAX = 8;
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

  // التذييل: امسح كل ما يحفظه هذا الجهاز
  var fg = document.getElementById('forget'), msg = document.querySelector('.forgot');
  function has() { return KEYS.some(function (k) { return get(k) !== null; }); }
  function paintForget() { if (fg) fg.hidden = !has(); }
  paintForget();
  if (fg) fg.addEventListener('click', function () {
    KEYS.forEach(function (k) { try { localStorage.removeItem(k); } catch (e) {} });
    document.documentElement.style.removeProperty('--ts');
    document.dispatchEvent(new Event('prefs-cleared'));
    render(); paintForget();
    if (msg) msg.textContent = 'مُسح. لم يعد هذا الجهاز يحفظ حجم الخط ولا ما قرأته.';
  });
})();
