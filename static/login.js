const form = document.getElementById('login');
    const password = document.getElementById('password');
    const toggle = document.getElementById('toggle');
    const submit = document.getElementById('submit');
    const label = document.getElementById('button-label');
    const error = document.getElementById('error');
    toggle.addEventListener('click', () => {
      const show = password.type === 'password';
      password.type = show ? 'text' : 'password';
      toggle.setAttribute('aria-pressed', String(show));
      toggle.setAttribute('aria-label', show ? 'Ẩn mật khẩu' : 'Hiện mật khẩu');
      document.getElementById('eye-slash').style.display = show ? '' : 'none';
      password.focus();
    });
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (submit.disabled) return;
      submit.disabled = true;
      label.textContent = 'Đang đăng nhập…';
      error.textContent = '';
      try {
        const response = await fetch('/api/auth/login', {
          method: 'POST',
          headers: {'Content-Type':'application/json'},
          body: JSON.stringify({password:password.value})
        });
        const data = await response.json();
        if (response.ok && data.success) {
          try { localStorage.removeItem('admin_token'); } catch (_) {}
          location.replace('/');
          return;
        }
        error.textContent = data.message || 'Không thể đăng nhập. Vui lòng thử lại.';
        password.focus();
      } catch (_) {
        error.textContent = 'Không thể kết nối máy chủ. Vui lòng thử lại.';
      } finally {
        submit.disabled = false;
        label.textContent = 'Đăng nhập';
      }
    });
