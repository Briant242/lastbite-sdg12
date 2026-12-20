(function () {
  const chips = document.querySelectorAll('.category-chip');
  chips.forEach((chip) => {
    chip.addEventListener('click', () => {
      chips.forEach((c) => {
        c.setAttribute('aria-checked', 'false');
      });
      chip.setAttribute('aria-checked', 'true');
    });
  });
})();
