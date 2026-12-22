// Loading states and page transitions. Loaded in <head> so it is ready before the first paint.
(function () {
  var root = document.documentElement;
  var reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;

  // Keyboard focus outline only for keyboard users.
  addEventListener('keydown', function (e) { if (e.key === 'Tab') root.classList.add('kbd'); }, true);
  addEventListener('pointerdown', function () { root.classList.remove('kbd'); }, true);

  // ── Image placeholders ──────────────────────────────────────────────
  function settle(img) {
    var box = img.closest && img.closest('.skel-img');
    if (box) box.classList.add('is-loaded');
  }
  document.addEventListener('load', function (e) { if (e.target.tagName === 'IMG') settle(e.target); }, true);
  document.addEventListener('error', function (e) { if (e.target.tagName === 'IMG') settle(e.target); }, true);
  document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('.skel-img img').forEach(function (img) { if (img.complete) settle(img); });
  });

  // ── Page skeleton for slow navigations ──────────────────────────────
  var SLOW_MS = 200, timer = null;
  function shapeFor(path) {
    if (path === '/explore') return 'grid';
    if (path.indexOf('/food/') === 0) return 'detail';
    return 'list';
  }
  function hideSkeleton() {
    clearTimeout(timer);
    var box = document.getElementById('page-skeleton');
    if (box) { box.hidden = true; box.textContent = ''; }
  }
  function scheduleSkeleton(url) {
    hideSkeleton();
    timer = setTimeout(function () {
      var box = document.getElementById('page-skeleton');
      var tpl = document.getElementById('skeleton-' + shapeFor(url.pathname));
      if (!box || !tpl) return;
      box.appendChild(tpl.content.cloneNode(true));
      box.hidden = false;
    }, SLOW_MS);
  }
  document.addEventListener('click', function (e) {
    if (e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    var a = e.target.closest && e.target.closest('a[href]');
    if (!a || a.target || a.hasAttribute('download')) return;
    var url = new URL(a.href, location.href);
    if (url.origin !== location.origin || (url.pathname === location.pathname && url.search === location.search && url.hash)) return;
    scheduleSkeleton(url);
  });

  // ── Busy buttons while a form is being sent ─────────────────────────
  var busy = [];
  function setBusy(el, on) {
    if (!el) return;
    el.classList.toggle('is-busy', on);
    el.setAttribute('aria-busy', on ? 'true' : 'false');
    if ('disabled' in el) el.disabled = on;
  }
  window.lbBusy = setBusy;
  document.addEventListener('submit', function (e) {
    var form = e.target;
    var button = e.submitter || form.querySelector('[type="submit"]');
    // wait a tick: validation or confirm() may still cancel the submit
    setTimeout(function () {
      if (e.defaultPrevented) return;
      if ((form.method || '').toLowerCase() === 'get') scheduleSkeleton(new URL(form.action, location.href));
      if (button) { setBusy(button, true); busy.push(button); }
    }, 0);
  });
  addEventListener('pageshow', function () {  // also after the Back button
    hideSkeleton();
    busy.splice(0).forEach(function (el) { setBusy(el, false); });
  });

  // ── Shared photo transition: only the tapped photo moves ────────────
  var NAME = 'product-photo';
  function productId(url) {
    var m = url && new URL(url, location.href).pathname.match(/^\/food\/(\d+)$/);
    return m ? m[1] : null;
  }
  function photoFor(id) { return id && document.querySelector('[data-photo="' + id + '"]'); }
  function clearNames() {
    document.querySelectorAll('[data-photo]').forEach(function (el) { el.style.viewTransitionName = ''; });
  }
  addEventListener('pageswap', function (e) {
    if (!e.viewTransition || !e.activation) return;
    var to = e.activation.entry && e.activation.entry.url;
    clearNames();
    var skeleton = document.getElementById('page-skeleton');
    if (reduce || (skeleton && !skeleton.hidden)) return;
    var here = productId(location.href);
    var el = photoFor(here || productId(to));
    // leaving a detail page: move the photo only when going back to a list
    if (el && (!here || /^\/(explore|nearby)$/.test(new URL(to).pathname))) el.style.viewTransitionName = NAME;
  });
  addEventListener('pagereveal', function (e) {
    var vt = e.viewTransition;
    var activation = window.navigation && window.navigation.activation;
    if (!vt || !activation || !activation.from || reduce) return;
    clearNames();
    var here = productId(location.href);
    var el = photoFor(here || productId(activation.from.url));
    if (!el) return;
    el.style.viewTransitionName = NAME;
    var round = getComputedStyle(el).borderTopLeftRadius;
    var other = here ? (/\/nearby$/.test(new URL(activation.from.url).pathname) ? '12px' : '50%') : '24px';
    vt.ready.then(function () {
      root.animate({ borderRadius: [other, round] },
        { duration: 300, easing: 'cubic-bezier(0.22, 1, 0.36, 1)', fill: 'both', pseudoElement: '::view-transition-group(' + NAME + ')' });
    }).catch(function () {});
    vt.finished.then(function () { el.style.viewTransitionName = ''; });
  });
})();
