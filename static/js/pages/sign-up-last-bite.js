(function () {
      const input = document.getElementById('signup-password');
      const toggle = document.getElementById('toggle-password');
      if (input && toggle) {
        toggle.addEventListener('click', () => {
          const isPwd = input.type === 'password';
          input.type = isPwd ? 'text' : 'password';
        });
      }
    })();
