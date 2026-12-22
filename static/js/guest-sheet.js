// Asks guests to sign in when they tap something that needs an account.
(() => {
  const sheet = document.getElementById('guest-sheet');
  if (!sheet.showModal) return;
  const signIn = sheet.querySelector('[data-sheet-signin]');
  const signUp = sheet.querySelector('[data-sheet-signup]');
  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;
  let openedFrom = null;

  function open(next) {
    const query = `?next=${encodeURIComponent(next)}`;
    signIn.href = sheet.dataset.signin + query;
    signUp.href = sheet.dataset.signup + query;
    openedFrom = document.activeElement;
    sheet.showModal();
    // Two frames: the browser has to paint the closed position before it can animate from it.
    requestAnimationFrame(() => requestAnimationFrame(() => {
      sheet.dataset.open = 'true';
    }));
  }

  function close() {
    if (sheet.dataset.open !== 'true') return;
    sheet.dataset.open = 'false';
    setTimeout(() => {
      sheet.close();
      openedFrom?.focus();
    }, reduceMotion ? 0 : 300);
  }

  // Capture phase, so this runs before the loading handlers. They skip cancelled events.
  document.addEventListener('click', (event) => {
    const link = event.target.closest('a[data-guest-gate]');
    if (!link || event.metaKey || event.ctrlKey || event.shiftKey || event.button) return;
    event.preventDefault();
    open(link.dataset.next);
  }, true);
  document.addEventListener('submit', (event) => {
    if (!event.target.matches('form[data-guest-gate]')) return;
    event.preventDefault();
    open(event.target.dataset.next);
  }, true);

  sheet.addEventListener('click', (event) => {
    if (event.target === sheet || event.target.closest('[data-sheet-close]')) close();
  });
  sheet.addEventListener('cancel', (event) => { // Escape key
    event.preventDefault();
    close();
  });
})();
