// Forms with passwords: show/hide button and checks while typing. The server checks everything again.
(() => {
  // Same rule as EMAIL_RE in utils.py
  const EMAIL = /^[A-Za-z0-9](?:[A-Za-z0-9._%+-]{0,62}[A-Za-z0-9])?@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}$/;

  document.querySelectorAll('[data-toggle-password]').forEach((button) => {
    const input = document.getElementById(button.dataset.togglePassword);
    button.addEventListener('click', () => {
      const show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      button.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
    });
  });

  function problemWith(input) {
    const rule = input.dataset.validate;
    if (!input.value) return '';
    if (rule === 'email' && !EMAIL.test(input.value.trim())) {
      return 'That email format is not valid. Example: name@gmail.com.';
    }
    if (rule === 'password' && input.value.length < 8) {
      return 'Password must be at least 8 characters.';
    }
    if (rule.startsWith('match:')) {
      const other = document.getElementById(rule.slice('match:'.length));
      if (input.value !== other.value) return 'The passwords do not match.';
    }
    return '';
  }

  function check(input) {
    const problem = problemWith(input);
    const field = input.closest('[data-field]');
    const error = field.querySelector('[data-error]');
    error.textContent = problem;
    error.classList.toggle('hidden', !problem);
    input.classList.toggle('field-error', Boolean(problem));
    const hint = field.querySelector('[data-hint]');
    if (hint) hint.classList.toggle('hidden', Boolean(problem));
    return !problem;
  }

  document.querySelectorAll('[data-validate]').forEach((input) => {
    input.addEventListener('blur', () => check(input));
    input.addEventListener('input', () => {
      if (input.classList.contains('field-error')) check(input);
    });
  });

  document.querySelectorAll('form').forEach((form) => {
    form.addEventListener('submit', (event) => {
      const invalid = [...form.querySelectorAll('[data-validate]')].filter((input) => !check(input));
      if (invalid.length) {
        event.preventDefault();
        invalid[0].focus();
      }
    });
  });
})();
