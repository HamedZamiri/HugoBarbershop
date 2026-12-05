/* Real customer authentication against Django REST API. */
(() => {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const fa = v => String(v).replace(/\d/g, d => '۰۱۲۳۴۵۶۷۸۹'[d]);
  const latin = v => String(v).replace(/[۰-۹]/g, d => d.charCodeAt(0) - 0x06f0).replace(/[٠-٩]/g, d => d.charCodeAt(0) - 0x0660);
  const views = $$('[data-view]');
  const tabs = $('[data-tabs]');
  const alertBox = $('[data-alert]');
  const state = { flow: null, phone: '', code: '', timer: null };
  const phonePattern = /^09\d{9}$/;
  const toPhone = value => {
    let p = latin(value).replace(/[^\d+]/g, '');
    if (p.startsWith('+98')) p = '0' + p.slice(3);
    else if (p.startsWith('0098')) p = '0' + p.slice(4);
    else if (p.startsWith('98') && p.length === 12) p = '0' + p.slice(2);
    else if (/^9\d{9}$/.test(p)) p = '0' + p;
    return p;
  };
  const errorMessage = error => {
    const data = error?.data || {};
    const values = Object.values(data).flat();
    return data.detail || data.message || values.find(v => typeof v === 'string') || error?.message || 'خطایی رخ داد. دوباره تلاش کنید.';
  };
  function alert(message, kind = 'error') {
    if (!alertBox) return;
    alertBox.textContent = message;
    alertBox.hidden = !message;
    alertBox.className = `alert alert--${kind}`;
  }
  function clearErrors(form) {
    $$('[data-err]', form).forEach(el => { el.textContent = ''; });
    $$('[aria-invalid="true"]', form).forEach(el => el.removeAttribute('aria-invalid'));
    alert('');
  }
  function fieldError(form, name, message) {
    const target = $(`[data-err="${name}"]`, form);
    if (target) target.textContent = message;
    const field = form.elements[name];
    field?.setAttribute?.('aria-invalid', 'true');
  }
  function show(name) {
    clearInterval(state.timer);
    views.forEach(view => { view.hidden = view.dataset.view !== name; });
    if (tabs) tabs.hidden = !['login', 'register'].includes(name);
    $$('[data-tab]').forEach(tab => tab.setAttribute('aria-selected', String(tab.dataset.tab === name)));
    alert('');
    const view = $(`[data-view="${name}"]`);
    (view?.querySelector('input:not([type=checkbox])') || view?.querySelector('h1'))?.focus?.();
  }
  function getPhone(form) {
    const phone = toPhone(form.elements.phone.value);
    if (!phonePattern.test(phone)) {
      fieldError(form, 'phone', 'شماره موبایل معتبر نیست. نمونه: ۰۹۱۲۳۴۵۶۷۸۹');
      form.elements.phone.focus();
      return null;
    }
    return phone;
  }
  function createOtpInputs() {
    const wrap = $('[data-otp]');
    if (!wrap || wrap.children.length) return;
    for (let i = 0; i < 6; i++) {
      const input = document.createElement('input');
      input.type = 'text'; input.inputMode = 'numeric'; input.autocomplete = i === 0 ? 'one-time-code' : 'off';
      input.maxLength = 1; input.pattern = '[0-9]'; input.setAttribute('aria-label', `رقم ${i + 1} کد`);
      input.addEventListener('input', () => {
        input.value = latin(input.value).replace(/\D/g, '').slice(-1);
        if (input.value && wrap.children[i + 1]) wrap.children[i + 1].focus();
      });
      input.addEventListener('keydown', e => {
        if (e.key === 'Backspace' && !input.value && wrap.children[i - 1]) wrap.children[i - 1].focus();
      });
      input.addEventListener('paste', e => {
        e.preventDefault();
        const digits = latin(e.clipboardData.getData('text')).replace(/\D/g, '').slice(0, 6);
        [...wrap.children].forEach((el, index) => { el.value = digits[index] || ''; });
        wrap.children[Math.min(digits.length, 5)].focus();
      });
      wrap.append(input);
    }
  }
  const otpValue = () => [...$('[data-otp]').children].map(el => el.value).join('');
  function startTimer(seconds = 60) {
    clearInterval(state.timer);
    const button = $('[data-resend]'), timer = $('[data-timer]'), number = $('[data-ring-num]');
    let remaining = Math.max(1, Number(seconds) || 60);
    button.hidden = true; timer.hidden = false;
    const tick = () => {
      number.textContent = fa(`${String(Math.floor(remaining / 60)).padStart(2, '0')}:${String(remaining % 60).padStart(2, '0')}`);
      if (remaining-- <= 0) { clearInterval(state.timer); timer.hidden = true; button.hidden = false; }
    };
    tick(); state.timer = setInterval(tick, 1000);
  }
  async function requestOtp(flow, phone) {
    const data = await HugoAPI.request('/auth/otp/request/', { method: 'POST', body: { phone, purpose: flow === 'register' ? 'registration' : 'password_reset' } });
    state.flow = flow; state.phone = phone;
    createOtpInputs();
    $('[data-otp-lead]').textContent = `کد شش‌رقمی ارسال‌شده به شماره ${fa(phone)} را وارد کنید.`;
    $('[data-edit]').textContent = 'ویرایش شماره';
    $('[data-otp]').querySelectorAll('input').forEach(el => { el.value = ''; el.removeAttribute('aria-invalid'); });
    show('otp'); startTimer(60);
    if (data.debug_code) alert(`کد آزمایشی: ${fa(data.debug_code)}`, 'ok');
  }
  function destination(data) {
    const next = new URLSearchParams(location.search).get('next');
    try {
      const url = new URL(data?.redirect || next || 'customer-profile.html', location.href);
      return url.origin === location.origin ? url.href : new URL('customer-profile.html', location.href).href;
    } catch (_) { return new URL('customer-profile.html', location.href).href; }
  }
  function finish(data, message) {
    const url = destination(data);
    $('[data-done-title]').textContent = 'خوش آمدید';
    $('[data-done-text]').textContent = message || 'ورود با موفقیت انجام شد. در حال انتقال به حساب کاربری…';
    $('[data-done-link]').href = url;
    show('done');
    setTimeout(() => location.assign(url), 700);
  }
  async function submit(form) {
    const flow = form.dataset.view;
    if (flow === 'login') {
      const phone = getPhone(form); if (!phone) return;
      const data = await HugoAPI.signIn('/auth/login/', { phone, password: form.elements.password.value });
      finish(data);
    } else if (flow === 'register' || flow === 'forgot') {
      const phone = getPhone(form); if (!phone) return;
      if (flow === 'register' && !form.elements.terms.checked) {
        fieldError(form, 'terms', 'برای ادامه باید قوانین را بپذیرید.'); return;
      }
      await requestOtp(flow, phone);
    } else if (flow === 'otp') {
      const code = otpValue();
      if (!/^\d{6}$/.test(code)) { fieldError(form, 'code', 'کد شش‌رقمی را کامل وارد کنید.'); return; }
      state.code = code;
      if (state.flow === 'register') {
        $('[data-profile-lead]').textContent = 'نام، نام خانوادگی و رمز عبور خود را وارد کنید.';
        show('profile');
      } else show('reset');
    } else if (flow === 'profile') {
      const firstName = form.elements.first_name.value.trim();
      const lastName = form.elements.last_name.value.trim();
      const password = form.elements.password.value;
      if (!firstName || !lastName) { fieldError(form, !firstName ? 'first_name' : 'last_name', 'این فیلد الزامی است.'); return; }
      if (password.length < 8) { fieldError(form, 'password', 'رمز عبور باید حداقل ۸ کاراکتر باشد.'); return; }
      const data = await HugoAPI.signIn('/auth/register/', { phone: state.phone, code: state.code, first_name: firstName, last_name: lastName, password });
      finish(data, 'حساب شما با موفقیت ساخته شد.');
    } else if (flow === 'reset') {
      const password = form.elements.password.value;
      if (password.length < 8) { fieldError(form, 'password', 'رمز عبور باید حداقل ۸ کاراکتر باشد.'); return; }
      if (password !== form.elements.confirm.value) { fieldError(form, 'confirm', 'تکرار رمز عبور مطابقت ندارد.'); return; }
      await HugoAPI.request('/auth/password/reset/', { method: 'POST', body: { phone: state.phone, code: state.code, new_password: password } });
      show('login'); alert('رمز عبور با موفقیت تغییر کرد. اکنون وارد شوید.', 'ok');
    }
  }

  document.addEventListener('click', e => {
    const go = e.target.closest('[data-go]');
    if (go) { if (go.dataset.go === 'email') return; show(go.dataset.go); }
    const tab = e.target.closest('[data-tab]');
    if (tab) show(tab.dataset.tab);
    if (e.target.closest('[data-edit]')) show(state.flow);
    if (e.target.closest('[data-resend]')) requestOtp(state.flow, state.phone).catch(err => alert(errorMessage(err)));
    const toggle = e.target.closest('[data-toggle-pass]');
    if (toggle) {
      const input = toggle.parentElement.querySelector('input');
      input.type = input.type === 'password' ? 'text' : 'password';
    }
  });
  views.forEach(form => form.addEventListener('submit', async e => {
    e.preventDefault(); if (form.dataset.busy) return;
    form.dataset.busy = '1'; const button = form.querySelector('[type="submit"]');
    if (button) button.disabled = true;
    clearErrors(form);
    try { await submit(form); }
    catch (error) { alert(errorMessage(error)); }
    finally { delete form.dataset.busy; if (button) button.disabled = false; }
  }));
  $('[data-demo-note]')?.remove();
  $('[data-view="email"]')?.remove();
  $$('[data-go="email"]').forEach(el => el.remove());
  createOtpInputs();
  show(location.hash === '#register' ? 'register' : location.hash === '#forgot' ? 'forgot' : 'login');

  // Google Identity Services: enabled only when a client ID is configured in js/config.js.
  const googleBox = $('[data-google-signin]');
  const clientId = window.HUGO_CONFIG?.googleClientId;
  if (googleBox && clientId) {
    const initGoogle = () => {
      if (!window.google?.accounts?.id) return;
      google.accounts.id.initialize({ client_id: clientId, callback: async response => {
        try {
          const data = await HugoAPI.signIn('/auth/google/', { credential: response.credential });
          finish(data);
        } catch (error) { alert(errorMessage(error)); }
      } });
      google.accounts.id.renderButton(googleBox, { theme: 'outline', size: 'large', width: 320, text: 'continue_with', locale: 'fa' });
    };
    if (window.google?.accounts?.id) initGoogle();
    else window.addEventListener('load', initGoogle, { once: true });
  } else if (googleBox) googleBox.hidden = true;
})();
