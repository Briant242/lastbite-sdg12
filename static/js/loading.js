// Loading states and page transitions. Loaded in <head>, because some of this must be ready
// before the first paint.
(() => {
  const root = document.documentElement;
  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;

  // Show focus outlines only to people using the keyboard.
  addEventListener('keydown', (event) => {
    if (event.key === 'Tab') root.classList.add('kbd');
  }, true);
  addEventListener('pointerdown', () => root.classList.remove('kbd'), true);

  // Photos shimmer until they have loaded (or failed).
  function stopShimmer(image) {
    const box = image.closest('.skel-img');
    if (box) box.classList.add('is-loaded');
  }
  for (const type of ['load', 'error']) {
    document.addEventListener(type, (event) => {
      if (event.target.tagName === 'IMG') stopShimmer(event.target);
    }, true);
  }
  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('.skel-img img').forEach((image) => {
      if (image.complete) stopShimmer(image);
    });
  });

  // If the next page is slow, cover this one with a skeleton shaped like it.
  const SHOW_AFTER = 200;
  const GIVE_UP_AFTER = 15000;
  let showTimer;
  let giveUpTimer;

  function shapeOf(path) {
    if (path === '/explore') return 'grid';
    if (path.startsWith('/food/')) return 'detail';
    return 'list';
  }

  function hideSkeleton() {
    clearTimeout(showTimer);
    clearTimeout(giveUpTimer);
    const skeleton = document.getElementById('page-skeleton');
    if (skeleton) {
      skeleton.hidden = true;
      skeleton.textContent = '';
    }
  }

  function showSkeletonSoon(url) {
    hideSkeleton();
    showTimer = setTimeout(() => {
      const skeleton = document.getElementById('page-skeleton');
      const template = document.getElementById(`skeleton-${shapeOf(url.pathname)}`);
      skeleton.append(template.content.cloneNode(true));
      skeleton.hidden = false;
    }, SHOW_AFTER);
    giveUpTimer = setTimeout(stopLoading, GIVE_UP_AFTER);
  }

  document.addEventListener('click', (event) => {
    if (event.defaultPrevented || event.button) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest('a[href]');
    if (!link || link.target || link.hasAttribute('download')) return;
    const url = new URL(link.href);
    const samePage = url.pathname === location.pathname && url.search === location.search;
    if (url.origin !== location.origin || (samePage && url.hash)) return;
    showSkeletonSoon(url);
  });

  // A button shows a spinner and cannot be pressed again while its request is running.
  const busyButtons = new Set();

  function setBusy(button, busy) {
    const hadFocus = document.activeElement === button;
    button.classList.toggle('is-busy', busy);
    button.setAttribute('aria-busy', String(busy));
    button.disabled = busy;
    if (busy) {
      busyButtons.add(button);
      if (hadFocus) button.dataset.refocus = '';
    } else {
      busyButtons.delete(button);
      if ('refocus' in button.dataset) button.focus({ preventScroll: true });
      delete button.dataset.refocus;
    }
  }
  window.setBusy = setBusy;

  document.addEventListener('submit', (event) => {
    const form = event.target;
    const button = event.submitter || form.querySelector('[type="submit"]');
    // Wait until the other submit handlers have run, because they may cancel it.
    setTimeout(() => {
      if (event.defaultPrevented) return;
      if (form.method === 'get') showSkeletonSoon(new URL(form.action));
      if (button) setBusy(button, true);
    });
  });

  function stopLoading() {
    hideSkeleton();
    busyButtons.forEach((button) => setBusy(button, false));
  }
  addEventListener('pageshow', stopLoading); // also runs after the Back button
  // The visitor pressed Stop, or the connection dropped.
  if (window.navigation) navigation.addEventListener('navigateerror', stopLoading);

  // Between a list and a product, the tapped photo moves to its new place.
  const PHOTO = 'product-photo';

  function productIn(url) {
    const match = url && new URL(url).pathname.match(/^\/food\/(\d+)$/);
    return match && match[1];
  }

  function photoOf(productId) {
    return productId && document.querySelector(`[data-photo="${productId}"]`);
  }

  function forgetPhotos() {
    document.querySelectorAll('[data-photo]').forEach((photo) => {
      photo.style.viewTransitionName = '';
    });
  }

  addEventListener('pageswap', (event) => {
    if (!event.viewTransition || !event.activation) return;
    forgetPhotos();
    const skeleton = document.getElementById('page-skeleton');
    if (reduceMotion || !skeleton.hidden) return;

    const target = event.activation.entry.url;
    const current = productIn(location.href);
    const photo = photoOf(current || productIn(target));
    const goingToList = /^\/(explore|nearby)$/.test(new URL(target).pathname);
    if (photo && (!current || goingToList)) photo.style.viewTransitionName = PHOTO;
  });

  addEventListener('pagereveal', (event) => {
    const from = window.navigation?.activation?.from?.url;
    if (!event.viewTransition || !from || reduceMotion) return;
    forgetPhotos();
    const current = productIn(location.href);
    const photo = photoOf(current || productIn(from));
    if (!photo) return;

    photo.style.viewTransitionName = PHOTO;
    // Photos are round on Explore, square in Nearby and large on the product page.
    let oldRadius = '24px';
    if (current) oldRadius = new URL(from).pathname === '/nearby' ? '12px' : '50%';
    const newRadius = getComputedStyle(photo).borderTopLeftRadius;

    event.viewTransition.ready.then(() => {
      root.animate(
        { borderRadius: [oldRadius, newRadius] },
        {
          duration: 300,
          easing: 'cubic-bezier(0.22, 1, 0.36, 1)',
          fill: 'both',
          pseudoElement: `::view-transition-group(${PHOTO})`,
        },
      );
    }).catch(() => {}); // the browser skipped the transition
    event.viewTransition.finished.then(forgetPhotos);
  });
})();
