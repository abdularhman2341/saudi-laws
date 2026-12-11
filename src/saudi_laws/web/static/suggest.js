// اقتراحات البحث الفورية لشريط الرئيسية والشريط العلوي (مع دعم لوحة المفاتيح)
(function () {
  var inputs = [document.getElementById('hq'), document.getElementById('q')].filter(Boolean);
  if (!inputs.length) return;

  var cache = {};

  function bind(inp) {
    var form = inp.closest('form');
    if (!form) return;
    form.classList.add('has-suggest');
    var box = document.createElement('div');
    box.className = 'suggest';
    box.setAttribute('role', 'listbox');
    box.hidden = true;
    form.appendChild(box);

    var items = [], active = -1, timer = null, ctrl = null;

    function close() {
      box.hidden = true;
      box.textContent = '';
      items = [];
      active = -1;
    }

    function setActive(i) {
      items.forEach(function (el) { el.classList.remove('active'); el.setAttribute('aria-selected', 'false'); });
      if (i < 0 || i >= items.length) { active = -1; return; }
      active = i;
      items[active].classList.add('active');
      items[active].setAttribute('aria-selected', 'true');
    }

    function render(data, q) {
      box.textContent = '';
      items = [];
      active = -1;
      var hasAny = !!(data.direct || (data.laws && data.laws.length));
      if (!q || q.length < 2) { close(); return; }

      if (data.direct) {
        var da = document.createElement('a');
        da.className = 'sug-item sug-direct';
        da.href = data.direct.url;
        da.setAttribute('role', 'option');
        var db = document.createElement('b'); db.textContent = data.direct.title;
        var ds = document.createElement('span'); ds.className = 'sug-badge'; ds.textContent = data.direct.meta;
        da.appendChild(db); da.appendChild(ds);
        box.appendChild(da);
        items.push(da);
      }

      if (data.laws && data.laws.length) {
        var hd = document.createElement('div');
        hd.className = 'sug-head';
        hd.textContent = 'أنظمة ولوائح مطابقة';
        box.appendChild(hd);
        data.laws.forEach(function (law) {
          var a = document.createElement('a');
          a.className = 'sug-item';
          a.href = law.url;
          a.setAttribute('role', 'option');
          var t = document.createElement('b'); t.textContent = law.title;
          var m = document.createElement('small'); m.textContent = law.kind + (law.meta ? ' · ' + law.meta : '');
          a.appendChild(t); a.appendChild(m);
          box.appendChild(a);
          items.push(a);
        });
      }

      var foot = document.createElement('div');
      foot.className = 'sug-foot';
      var sAll = document.createElement('a');
      sAll.className = 'sug-item sug-action';
      sAll.href = '/search?q=' + encodeURIComponent(q);
      sAll.setAttribute('role', 'option');
      sAll.textContent = 'ابحث عن «' + q + '» في نصوص الأنظمة';
      var sJud = document.createElement('a');
      sJud.className = 'sug-item sug-action';
      sJud.href = '/judgments?q=' + encodeURIComponent(q);
      sJud.setAttribute('role', 'option');
      sJud.textContent = 'ابحث في الأحكام القضائية';
      foot.appendChild(sAll);
      foot.appendChild(sJud);
      box.appendChild(foot);
      items.push(sAll, sJud);

      box.hidden = !hasAny && q.length < 3;
    }

    function query(q) {
      if (q.length < 2) { close(); return; }
      if (cache[q]) { render(cache[q], q); return; }
      if (ctrl) ctrl.abort();
      ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
      fetch('/api/suggest?q=' + encodeURIComponent(q), {
        headers: { Accept: 'application/json' },
        signal: ctrl ? ctrl.signal : undefined
      })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (data) {
          if (!data || inp.value.trim() !== q) return;
          cache[q] = data;
          render(data, q);
        })
        .catch(function () {});
    }

    inp.addEventListener('input', function () {
      var q = inp.value.trim();
      clearTimeout(timer);
      if (q.length < 2) { close(); return; }
      timer = setTimeout(function () { query(q); }, 150);
    });

    inp.addEventListener('focus', function () {
      var q = inp.value.trim();
      if (q.length >= 2 && cache[q]) render(cache[q], q);
    });

    inp.addEventListener('keydown', function (e) {
      if (box.hidden || !items.length) return;
      if (e.key === 'ArrowDown') { e.preventDefault(); setActive((active + 1) % items.length); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); setActive((active - 1 + items.length) % items.length); }
      else if (e.key === 'Escape') { close(); }
      else if (e.key === 'Enter' && active >= 0) {
        e.preventDefault();
        window.location.href = items[active].href;
      }
    });

    document.addEventListener('click', function (e) {
      if (!form.contains(e.target)) close();
    });
  }

  inputs.forEach(bind);
})();
