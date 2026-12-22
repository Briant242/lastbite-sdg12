// Toasts and the in-app back button.
(function () {
  var reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  function dismiss(t) {
    if (!t || t.dataset.leaving) return;
    if (reduce) { t.remove(); return; }
    t.dataset.leaving = 'true';
    t.addEventListener('animationend', function () { t.remove(); }, { once: true });
    setTimeout(function () { t.remove(); }, 400);
  }
  document.querySelectorAll('[data-toast]').forEach(function (t) {
    var ms = t.dataset.toast === 'error' ? 7000 : 4000;
    var timer = setTimeout(function () { dismiss(t); }, ms);
    t.addEventListener('pointerenter', function () { clearTimeout(timer); });
    t.addEventListener('pointerleave', function () { timer = setTimeout(function () { dismiss(t); }, 1500); });
    var close = t.querySelector('[data-toast-close]');
    if (close) close.addEventListener('click', function () { clearTimeout(timer); dismiss(t); });
  });
  // Use history only when the previous page is ours; otherwise follow the link.
  document.querySelectorAll('[data-back]').forEach(function (a) {
    a.addEventListener('click', function (e) {
      if (history.length > 1 && document.referrer.indexOf(location.origin + '/') === 0) { e.preventDefault(); history.back(); }
    });
  });
})();
