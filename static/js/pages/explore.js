(() => {
  const button = document.getElementById('search-toggle');
  const panel = document.getElementById('search-wrap');
  const input = document.getElementById('search-input');

  button.addEventListener('click', () => {
    const open = panel.dataset.open !== 'true';
    panel.dataset.open = open;
    button.setAttribute('aria-expanded', open);
    if (open) setTimeout(() => input.focus({ preventScroll: true }), 120);
  });
})();
