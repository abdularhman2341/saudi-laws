// تصفية فورية لقائمة (فهرس النظام، قائمة الأنظمة) أثناء الكتابة + شرائح تصفية الحالة؛ Enter يبقى بحثًا كاملًا.
(function () {
  var AR = "٠١٢٣٤٥٦٧٨٩";
  function ar(n) { return String(n).replace(/\d/g, function (d) { return AR[d]; }); }
  function norm(s) {
    return (s || "").replace(/[ً-ْـ]/g, "").replace(/[أإآ]/g, "ا").replace(/ى/g, "ي").replace(/ة/g, "ه")
      .replace(/[٠-٩]/g, function (d) { return String(AR.indexOf(d)); }).toLowerCase().trim();
  }
  document.querySelectorAll("input[data-filter]").forEach(function (inp) {
    var listId = inp.getAttribute("data-filter");
    var list = document.getElementById(listId);
    if (!list) return;
    var items = Array.prototype.slice.call(list.querySelectorAll("li"));
    var keys = items.map(function (li) { return " " + norm(li.textContent) + " "; });
    var groups = Array.prototype.slice.call(list.querySelectorAll("details"));
    var wasOpen = groups.map(function (d) { return d.open; });
    var empty = document.createElement("p");
    empty.className = "empty"; empty.hidden = true; empty.setAttribute("role", "status");
    list.parentNode.insertBefore(empty, list.nextSibling);

    var countEl = document.querySelector('[data-filter-count="' + listId + '"]');
    var stGroup = document.querySelector('[data-stfilter="' + listId + '"]');
    var stMode = "all";

    function matchStatus(li) {
      if (stMode === "all") return true;
      if (stMode === "amended") return li.getAttribute("data-amended") === "1";
      if (stMode === "repealed") return li.getAttribute("data-repealed") === "1";
      if (stMode === "in_force") return li.getAttribute("data-inforce") === "1";
      return true;
    }

    function apply() {
      var q = norm(inp.value), n = 0;
      var words = q.split(/\s+/).filter(Boolean);
      items.forEach(function (li, i) {
        var textOk = words.every(function (w) { return /^\d+$/.test(w) ? keys[i].indexOf(" " + w + " ") >= 0 : keys[i].indexOf(w) >= 0; });
        var ok = textOk && matchStatus(li);
        li.hidden = !ok; if (ok) n++;
      });
      groups.forEach(function (d, i) {
        var any = d.querySelector("li:not([hidden])");
        d.hidden = (words.length > 0 || stMode !== "all") && !any;
        d.open = (words.length || stMode !== "all") ? !!any : wasOpen[i];
      });
      if (countEl) {
        countEl.textContent = (words.length || stMode !== "all")
          ? "يعرض " + ar(n) + " من " + ar(items.length)
          : "";
      }
      empty.hidden = n > 0;
      empty.textContent = n ? "" : "لم نجد نتائج مطابقة" + (inp.value ? " لـ«" + inp.value + "»" : "") + " في هذه القائمة.";
    }

    inp.addEventListener("input", apply);
    if (stGroup) {
      stGroup.querySelectorAll("[data-st]").forEach(function (b) {
        b.addEventListener("click", function () {
          stMode = b.getAttribute("data-st") || "all";
          stGroup.querySelectorAll("[data-st]").forEach(function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
          apply();
        });
      });
    }
  });
})();
