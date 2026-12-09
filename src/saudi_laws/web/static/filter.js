// تصفية فورية لقائمة (فهرس النظام، قائمة الأنظمة) أثناء الكتابة؛ Enter يبقى بحثًا كاملًا.
(function () {
  var AR = "٠١٢٣٤٥٦٧٨٩";
  function norm(s) {
    return (s || "").replace(/[ً-ْـ]/g, "").replace(/[أإآ]/g, "ا").replace(/ى/g, "ي").replace(/ة/g, "ه")
      .replace(/[٠-٩]/g, function (d) { return String(AR.indexOf(d)); }).toLowerCase().trim();
  }
  document.querySelectorAll("input[data-filter]").forEach(function (inp) {
    var list = document.getElementById(inp.getAttribute("data-filter"));
    if (!list) return;
    var items = Array.prototype.slice.call(list.children);
    var keys = items.map(function (li) { return norm(li.textContent); });
    var empty = document.createElement("p");
    empty.className = "empty"; empty.hidden = true; empty.setAttribute("role", "status");
    list.parentNode.insertBefore(empty, list.nextSibling);
    inp.addEventListener("input", function () {
      var q = norm(inp.value), n = 0;
      var words = q.split(/\s+/).filter(Boolean);
      items.forEach(function (li, i) {
        var ok = words.every(function (w) { return keys[i].indexOf(w) >= 0; });
        li.hidden = !ok; if (ok) n++;
      });
      empty.hidden = n > 0;
      empty.textContent = n ? "" : "لم نجد «" + inp.value + "» في هذه القائمة. اضغط Enter للبحث في النصوص.";
    });
  });
})();
