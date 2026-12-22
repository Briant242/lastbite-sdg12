// Small helpers used on every page: toasts, back button, copy button, "are you sure?" questions.
(() => {
  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;

  function dismiss(toast) {
    if (reduceMotion) {
      toast.remove();
      return;
    }
    toast.dataset.leaving = 'true'; // starts the CSS animation
    setTimeout(() => toast.remove(), 220);
  }

  document.querySelectorAll('[data-toast]').forEach((toast) => {
    const visibleFor = toast.dataset.toast === 'error' ? 7000 : 4000;
    let timer = setTimeout(dismiss, visibleFor, toast);
    toast.addEventListener('pointerenter', () => clearTimeout(timer));
    toast.addEventListener('pointerleave', () => {
      timer = setTimeout(dismiss, 1500, toast);
    });
    toast.querySelector('[data-toast-close]').addEventListener('click', () => {
      clearTimeout(timer);
      dismiss(toast);
    });
  });

  // Go back in history only if the previous page was ours. Otherwise the link works normally.
  document.querySelectorAll('[data-back]').forEach((link) => {
    link.addEventListener('click', (event) => {
      if (history.length > 1 && document.referrer.startsWith(location.origin + '/')) {
        event.preventDefault();
        history.back();
      }
    });
  });

  document.querySelectorAll('[data-copy]').forEach((button) => {
    button.addEventListener('click', async () => {
      const input = document.getElementById(button.dataset.copy);
      input.select(); // so it can still be copied by hand if the browser refuses
      await navigator.clipboard.writeText(input.value);
      button.textContent = 'Copied';
    });
  });

  document.addEventListener('submit', (event) => {
    const question = event.target.dataset.confirm;
    if (question && !confirm(question)) event.preventDefault();
  });
})();
