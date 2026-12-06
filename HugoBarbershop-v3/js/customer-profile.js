/* HUGO Customer Portal - Vanilla JavaScript */
(() => {
  'use strict';

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const state = { data: null, page: 'overview', appointmentTab: 'upcoming', expanded: new Set(), busy: false };
  const STATUS = { pending: 'در انتظار تأیید', confirmed: 'تأییدشده', rejected: 'ردشده', cancelled: 'لغوشده', completed: 'انجام‌شده', no_show: 'عدم مراجعه' };
  const PAYMENT = { pending: 'در انتظار پرداخت / بررسی', paid: 'پرداخت‌شده', failed: 'پرداخت ناموفق', expired: 'مهلت پرداخت پایان یافته', refunded: 'بازپرداخت‌شده', not_required: 'پرداخت لازم نیست' };
  const METHODS = { card_transfer: 'کارت‌به‌کارت', wallet: 'کیف پول', online: 'پرداخت آنلاین', in_person: 'پرداخت حضوری' };
  const ATTEMPTS = { pending: 'در انتظار بررسی', approved: 'تأییدشده', rejected: 'ردشده' };

  function apiBase() {
    const configured = window.HUGO_CONFIG && window.HUGO_CONFIG.apiBase;
    if (configured) return String(configured).replace(/\/+$/, '');
    if (['localhost', '127.0.0.1'].includes(location.hostname)) return `http://${location.hostname}:8000/api/v1`;
    return '/api/v1';
  }
  let accessToken = null;
  let refreshPromise = null;

  class HugoApiError extends Error { constructor(message, status) { super(message); this.status = status; } }
  async function parseResponse(response) {
    const type = response.headers.get('content-type') || '';
    let data = {};
    if (type.includes('application/json')) { try { data = await response.json(); } catch (_) { data = {}; } }
    if (!response.ok) throw new HugoApiError(data.detail || data.message || `خطای سرور (${response.status})`, response.status);
    if (!type.includes('application/json')) throw new HugoApiError('پاسخ سرور هوگو دریافت نشد. از فعال بودن سرویس /api/v1 اطمینان حاصل کنید.', 503);
    return data;
  }
  async function refreshSession() {
    if (!refreshPromise) {
      refreshPromise = fetch(`${apiBase()}/auth/customer/refresh/`, { method: 'POST', credentials: 'include', headers: { Accept: 'application/json' } })
        .then(parseResponse).then(data => { accessToken = data.access || null; return data; })
        .catch(error => { accessToken = null; throw error; })
        .finally(() => { refreshPromise = null; });
    }
    return refreshPromise;
  }
  async function request(path, options = {}, retried = false) {
    // Allows the main Hugo site to inject its existing API client if it exposes this bridge.
    if (window.HugoAPI && typeof window.HugoAPI.request === 'function') return window.HugoAPI.request(path, options);
    const isForm = typeof FormData !== 'undefined' && options.body instanceof FormData;
    const headers = { Accept: 'application/json' };
    if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
    if (!isForm && options.body !== undefined) headers['Content-Type'] = 'application/json';
    const init = { method: options.method || 'GET', credentials: 'include', headers };
    if (options.body !== undefined) init.body = isForm ? options.body : JSON.stringify(options.body);
    const response = await fetch(`${apiBase()}${path}`, init);
    if (response.status === 401 && !retried && !path.includes('/auth/customer/')) {
      try { await refreshSession(); return request(path, options, true); } catch (_) { accessToken = null; }
    }
    return parseResponse(response);
  }
  const list = value => Array.isArray(value) ? value : (Array.isArray(value?.results) ? value.results : []);
  const api = {
    async fetchPortalData() {
      const [user, appointments, wallet, transactions, topups] = await Promise.all([
        request('/auth/me/'), request('/appointments/mine/'), request('/wallet/'), request('/wallet/transactions/'), request('/wallet/topups/mine/')
      ]);
      return { user, appointments: list(appointments), wallet, transactions: list(transactions), topups: list(topups) };
    },
    updateProfile: payload => request('/auth/me/', { method: 'PATCH', body: payload }),
    cancelAppointment: id => request(`/appointments/${encodeURIComponent(id)}/cancel/`, { method: 'POST', body: {} }),
    retryReceipt: (id, file) => { const body = new FormData(); body.append('receipt', file); return request(`/appointments/${encodeURIComponent(id)}/payment/receipt/`, { method: 'POST', body }); },
    topup: (amount, file) => { const body = new FormData(); body.append('amount', String(amount)); body.append('receipt', file); return request('/wallet/topups/', { method: 'POST', body }); },
    async logout() { if (window.HugoAPI && typeof window.HugoAPI.logout === 'function') return window.HugoAPI.logout(); try { await request('/auth/customer/logout/', { method: 'POST', body: {} }); } finally { accessToken = null; } }
  };

  function iconSvg(name, className = '') { return `<svg class="ui-icon ${className}" aria-hidden="true" focusable="false"><use href="assets/icons/untitled-ui-line.svg#${name}"></use></svg>`; }
  function esc(value) { return String(value ?? '').replace(/[&<>"']/g, ch => ({ '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;' }[ch])); }
  function fa(value) { return String(value ?? '').replace(/\d/g, d => '۰۱۲۳۴۵۶۷۸۹'[Number(d)]); }
  function money(value) { return `${new Intl.NumberFormat('fa-IR').format(Number(value || 0))} تومان`; }
  function dateTime(value) {
    if (!value) return '—'; const date = new Date(value); if (!Number.isFinite(date.getTime())) return '—';
    return new Intl.DateTimeFormat('fa-IR', { dateStyle: 'full', timeStyle: 'short', timeZone: 'Asia/Tehran' }).format(date);
  }
  function active(a) { return a.status === 'pending' || a.status === 'confirmed'; }
  function statusClass(status) {
    if (['confirmed','completed','paid','approved'].includes(status)) return 'success';
    if (['pending'].includes(status)) return 'warning';
    if (['rejected','cancelled','no_show','failed','expired'].includes(status)) return 'danger';
    return '';
  }
  function badge(status, labels = STATUS) { return `<span class="status ${statusClass(status)}">${esc(labels[status] || status || '—')}</span>`; }
  function empty(title, description) { return `<div class="empty-state"><strong>${esc(title)}</strong><p>${esc(description)}</p></div>`; }
  function showToast(message, type = 'success') {
    const el = document.createElement('div'); el.className = `toast ${type}`; el.textContent = message; $('#toast-region').append(el); setTimeout(() => el.remove(), 4200);
  }
  function setBusy(button, busy, text) { if (!button) return; button.disabled = busy; if (busy) { button.dataset.originalText = button.textContent; button.textContent = text || 'در حال انجام…'; } else if (button.dataset.originalText) { button.textContent = button.dataset.originalText; delete button.dataset.originalText; } }
  function fullName() { const u = state.data?.user || {}; return `${u.first_name || ''} ${u.last_name || ''}`.trim() || 'مشتری هوگو'; }
  function sortedByDate(items, field, desc = false) { return [...items].sort((a,b) => (new Date(a[field]).getTime() - new Date(b[field]).getTime()) * (desc ? -1 : 1)); }
  function retryState(a) {
    if (a.payment_method !== 'card_transfer') return 'none';
    const attempts = [...(a.payment_attempts || [])].sort((x,y) => Number(x.attempt_number || 0) - Number(y.attempt_number || 0));
    const latest = attempts[attempts.length - 1]; if (!latest) return 'none';
    const count = Number(a.receipt_attempts ?? attempts.length); const deadline = a.payment_deadline ? new Date(a.payment_deadline).getTime() : NaN;
    const deadlineOpen = Number.isFinite(deadline) && deadline > Date.now();
    if (latest.status === 'approved') return 'approved'; if (latest.status === 'pending') return 'pending_review';
    if (active(a) && a.payment_status === 'pending' && count < 3 && deadlineOpen) return 'can_retry';
    if (count >= 3) return 'max_attempts_reached'; if (a.status === 'cancelled') return 'cancelled';
    return deadlineOpen ? 'unavailable' : 'deadline_expired';
  }
  function validateReceipt(file) {
    if (!file) return 'ابتدا تصویر رسید جدید را انتخاب کنید.';
    if (!['image/jpeg','image/png','image/webp'].includes(file.type)) return 'فرمت فایل باید JPG، PNG یا WEBP باشد.';
    return null;
  }
  function pageHeader(title, subtitle) { return `<header class="page-heading"><h1>${esc(title)}</h1><p>${esc(subtitle)}</p></header>`; }

  function showPage(page) {
    if (!$(`#page-${page}`)) page = 'overview';
    state.page = page;
    $$('.page').forEach(el => el.classList.toggle('active', el.id === `page-${page}`));
    $$('.nav-link[data-page]').forEach(el => el.classList.toggle('active', el.dataset.page === page));
    const section = $(`#page-${page}`); document.title = `${section?.dataset.title || 'پنل مشتری'} | HUGO Barbershop`;
    closeMobileMenu();
    if (location.hash !== `#${page}`) history.replaceState(null, '', `#${page}`);
    if (state.data) renderCurrentPage();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }
  function updateUserHeader() {
    const name = fullName(); $('#greeting').textContent = `سلام، ${name}`; $('#hero-greeting').textContent = `خوش برگشتی، ${name}؛ مدیریت نوبت‌ها، پرداخت‌ها و خدمات پیرایش شما در یک نگاه`;
    $('#user-phone').textContent = state.data?.user?.phone || 'حساب مشتری HUGO Barbershop';
    $('#user-avatar').textContent = name.split(/\s+/).filter(Boolean).slice(0,2).map(p => p[0]).join(' ') || 'H';
  }

  function renderOverview() {
    const all = state.data.appointments || [];
    const upcoming = sortedByDate(
      all.filter(a => active(a) && new Date(a.starts_at).getTime() >= Date.now()),
      'starts_at'
    );
    const next = upcoming[0];
    const balance = Number(state.data.wallet?.balance || 0);

    $('#overview-data').innerHTML = `
      <section class="overview-stats" aria-label="خلاصه حساب">
        <article class="overview-stat panel">
          <span class="overview-stat-icon">${iconSvg('calendar')}</span>
          <div class="overview-stat-copy">
            <small>نوبت‌های آینده</small>
            <strong>${fa(upcoming.length)} <span>نوبت</span></strong>
            <p>رزروهای فعال حساب شما</p>
          </div>
          <button class="btn btn-secondary" type="button" data-page="appointments">مشاهده همه ${iconSvg('arrow-left')}</button>
        </article>
        <article class="overview-stat panel">
          <span class="overview-stat-icon">${iconSvg('wallet-01')}</span>
          <div class="overview-stat-copy">
            <small>موجودی کیف پول</small>
            <strong>${esc(money(balance))}</strong>
            <p>اعتبار قابل استفاده شما</p>
          </div>
          <button class="btn btn-primary" type="button" data-action="open-topup">${iconSvg('plus')} شارژ کیف پول</button>
        </article>
      </section>
      <section class="overview-next panel" aria-label="نوبت بعدی">
        <div class="overview-next-art" aria-hidden="true">
          ${iconSvg('scissors-01')}
          <span>HUGO</span>
        </div>
        <div class="overview-next-copy">
          <div class="overview-next-kicker"><i></i> نوبت بعدی شما</div>
          ${next ? `
            <div class="overview-next-title">${esc(next.service_name_snapshot || next.service || 'خدمت')}</div>
            <div class="overview-next-meta">
              <span>${iconSvg('calendar')} ${esc(dateTime(next.starts_at))}</span>
              <span>${iconSvg('user-01')} آرایشگر: ${esc(next.barber_name || 'تعیین‌نشده')}</span>
            </div>
            <div class="overview-next-bottom">
              ${badge(next.status)}
              <strong>${esc(money(next.payment_amount))}</strong>
            </div>
            <button class="btn btn-primary" type="button" data-page="appointments">مشاهده جزئیات ${iconSvg('arrow-left')}</button>
          ` : `
            <p class="overview-next-empty">در حال حاضر نوبت آینده‌ای ثبت نشده است. برای انتخاب زمان مناسب، نوبت جدید رزرو کنید.</p>
            <a class="btn btn-primary" href="book.html">${iconSvg('plus')} رزرو نوبت</a>
          `}
        </div>
      </section>`;
  }

  function renderAppointmentCard(a) {
    const expanded = state.expanded.has(String(a.id)); const attempts = [...(a.payment_attempts || [])].sort((x,y) => Number(x.attempt_number || 0) - Number(y.attempt_number || 0));
    const retry = retryState(a); const canCancel = active(a);
    let details = '';
    if (expanded) {
      details = `<div class="record-details">${a.customer_note ? `<p><b>توضیحات شما:</b> ${esc(a.customer_note)}</p>` : ''}${a.cancellation_reason ? `<p class="status danger">علت لغو: ${esc(a.cancellation_reason)}</p>` : ''}
        ${attempts.length ? `<div class="attempt-list"><h4>تاریخچه رسیدهای پرداخت</h4>${attempts.map(item => `<div class="attempt-row"><span>ارسال ${fa(item.attempt_number)}: ${esc(ATTEMPTS[item.status] || item.status)}</span><span>${item.rejection_reason ? `دلیل رد: ${esc(item.rejection_reason)}` : ''}</span></div>`).join('')}
        ${retry === 'can_retry' ? `<form class="inline-form" data-retry-form="${esc(a.id)}"><small>مهلت ارسال مجدد تا ${esc(dateTime(a.payment_deadline))} است.</small><input type="file" name="receipt" accept="image/jpeg,image/png,image/webp" required><p class="form-error"></p><button class="btn btn-primary" type="submit">ارسال مجدد رسید</button></form>` : retryMessage(retry)}</div>` : ''}</div>`;
    }
    return `<article class="record-card"><div class="record-main"><div><div style="margin-bottom:8px">${badge(a.status)} ${retry === 'can_retry' ? '<span class="status danger">نیازمند ارسال مجدد رسید</span>' : ''}</div><h3 class="record-title">${iconSvg('scissors-01')} ${esc(a.service_name_snapshot || a.service || 'خدمت')}</h3><div class="record-meta"><span>${iconSvg('calendar')} ${esc(dateTime(a.starts_at))}</span><span>${iconSvg('user-01')} ${esc(a.barber_name || 'تعیین‌نشده')}</span>${a.duration_snapshot ? `<span>${iconSvg('clock')} ${fa(a.duration_snapshot)} دقیقه</span>` : ''}</div></div><div class="record-side"><p class="record-amount">${esc(money(a.payment_amount))}</p><p class="record-sub">${esc(PAYMENT[a.payment_status] || a.payment_status)}</p><div class="record-actions"><button class="btn btn-outline" data-action="toggle-appointment" data-id="${esc(a.id)}">${expanded ? 'بستن جزئیات' : 'مشاهده جزئیات'}⌄</button>${canCancel ? `<button class="btn btn-outline" data-action="cancel-appointment" data-id="${esc(a.id)}">درخواست لغو نوبت</button>` : ''}</div></div></div>${details}</article>`;
  }
  function retryMessage(stateName) {
    const messages = { max_attempts_reached:'هر سه رسید رد شده‌اند و این نوبت به‌صورت خودکار لغو شده است.', cancelled:'این نوبت لغو شده و امکان ارسال رسید جدید وجود ندارد.', deadline_expired:'مهلت ارسال مجدد به پایان رسیده است.', pending_review:'رسید شما ارسال شده و منتظر بررسی آرایشگاه است.', approved:'رسید این نوبت تأیید شده است.' };
    return messages[stateName] ? `<p class="record-sub">${messages[stateName]}</p>` : '';
  }
  function renderAppointments() {
    const all = state.data.appointments || []; const upcoming = sortedByDate(all.filter(a => active(a) && new Date(a.starts_at).getTime() >= Date.now()), 'starts_at');
    const completed = sortedByDate(all.filter(a => a.status === 'completed'), 'starts_at', true);
    const cancelled = sortedByDate(all.filter(a => ['cancelled','rejected','no_show'].includes(a.status)), 'starts_at', true);
    const groups = { upcoming, completed, cancelled }; $('#count-upcoming').textContent = fa(upcoming.length); $('#count-completed').textContent = fa(completed.length); $('#count-cancelled').textContent = fa(cancelled.length);
    $$('#appointment-tabs .tab').forEach(el => el.classList.toggle('active', el.dataset.tab === state.appointmentTab));
    const items = groups[state.appointmentTab] || upcoming;
    const messages = { upcoming:['نوبت آینده‌ای ثبت نشده است','در حال حاضر نوبت فعالی برای آینده در حساب شما وجود ندارد.'], completed:['نوبت انجام‌شده‌ای ثبت نشده است','پس از انجام خدمات، سوابق نوبت‌های شما در اینجا نمایش داده می‌شود.'], cancelled:['نوبت لغوشده‌ای وجود ندارد','نوبت‌های لغوشده یا ردشده به همراه علت آن در این بخش نگهداری می‌شوند.'] };
    $('#appointments-list').innerHTML = items.length ? items.map(renderAppointmentCard).join('') : empty(...messages[state.appointmentTab]);
  }

  function renderPayments() {
    const appointments = [...(state.data.appointments || [])].sort((a,b) => new Date(b.starts_at) - new Date(a.starts_at));
    if (!appointments.length) { $('#payments-list').innerHTML = empty('پرداختی ثبت نشده است','پس از ثبت نوبت یا پرداخت، سوابق آن در این بخش نمایش داده می‌شود.'); return; }
    $('#payments-list').innerHTML = appointments.map(a => {
      const attempts = [...(a.payment_attempts || [])].sort((x,y) => Number(x.attempt_number || 0) - Number(y.attempt_number || 0)); const retry = retryState(a);
      return `<article class="record-card"><div class="record-main"><div><h3 class="record-title">${esc(a.service_name_snapshot || a.service || 'خدمت')}</h3><div class="record-meta"><span>${esc(dateTime(a.starts_at))}</span><span>${esc(METHODS[a.payment_method || ''] || a.payment_method || '—')}</span></div></div><div class="record-side"><p class="record-amount">${esc(money(a.payment_amount))}</p><p class="record-sub">${esc(PAYMENT[a.payment_status] || a.payment_status)}</p>${badge(a.payment_status, PAYMENT)}</div></div>
      ${attempts.length ? `<div class="attempt-list"><h4>سوابق ارسال رسید</h4>${attempts.map(item => `<div class="attempt-row"><span>ارسال ${fa(item.attempt_number)} · ${esc(ATTEMPTS[item.status] || item.status)}</span><span>${item.rejection_reason ? `دلیل رد: ${esc(item.rejection_reason)}` : ''}</span></div>`).join('')}
      ${retry === 'can_retry' ? `<form class="inline-form" data-retry-form="${esc(a.id)}"><small>مهلت ارسال مجدد تا ${esc(dateTime(a.payment_deadline))} است.</small><input type="file" name="receipt" accept="image/jpeg,image/png,image/webp" required><p class="form-error"></p><button class="btn btn-primary" type="submit">ارسال مجدد رسید</button></form>` : retryMessage(retry)}</div>` : ''}</article>`;
    }).join('');
  }

  function renderWallet() {
    const transactions = (state.data.transactions || []).map(tx => ({ id: `tx-${tx.id ?? tx.created_at}`, date: tx.created_at, title: tx.transaction_type_display || tx.transaction_type, description: tx.description || (tx.appointment_id ? `نوبت شماره ${tx.appointment_id}` : 'تراکنش کیف پول'), amount: Number(tx.amount || 0), debit: tx.direction === 'debit' || Number(tx.amount || 0) < 0, status: 'ثبت‌شده' }));
    const topups = (state.data.topups || []).map(req => ({ id: `topup-${req.id ?? req.created_at}`, date: req.created_at, title: 'درخواست شارژ کیف پول', description: req.status === 'rejected' && req.rejection_reason ? `دلیل رد: ${req.rejection_reason}` : 'درخواست شارژ از طریق رسید کارت‌به‌کارت', amount: Number(req.amount || 0), debit: false, status: req.status === 'approved' ? 'تأییدشده' : req.status === 'rejected' ? 'ردشده' : 'در انتظار بررسی' }));
    const rows = [...transactions, ...topups].sort((a,b) => new Date(b.date) - new Date(a.date));
    $('#wallet-data').innerHTML = `<section class="wallet-hero"><div><small>موجودی قابل استفاده</small><strong>${esc(money(state.data.wallet?.balance))}</strong><p>درخواست‌های شارژ از طریق رسید کارت‌به‌کارت و پس از بررسی مدیر ثبت می‌شوند.</p></div><button class="btn btn-primary" data-action="open-topup">${iconSvg('plus')} شارژ کیف پول</button></section><h2 class="wallet-section-title">گردش مالی و درخواست‌های شارژ</h2>${rows.length ? `<section class="panel">${rows.map(row => `<div class="transaction-row"><div class="transaction-info"><span class="transaction-icon">${iconSvg(row.debit ? 'arrow-up-right' : 'arrow-down-left')}</span><div><strong>${esc(row.title)}</strong><small>${esc(row.description)}</small><small>${esc(dateTime(row.date))}</small></div></div><div class="transaction-amount">${row.debit ? '− ' : '+ '}${esc(money(Math.abs(row.amount)))}<small>${esc(row.status)}</small></div></div>`).join('')}</section>` : empty('تراکنشی ثبت نشده است','هنوز تراکنش یا درخواست شارژی در کیف پول شما ثبت نشده است.')}`;
  }

  function renderHistory() {
    const past = (state.data.appointments || []).filter(a => !(active(a) && new Date(a.starts_at).getTime() >= Date.now())).sort((a,b) => new Date(b.starts_at) - new Date(a.starts_at));
    $('#history-list').innerHTML = past.length ? `<section class="panel">${past.map(a => `<article class="history-row"><div><h3>${esc(a.service_name_snapshot || a.service || 'خدمت')}</h3><p>آرایشگر: ${esc(a.barber_name || 'تعیین‌نشده')} · ${esc(dateTime(a.starts_at))}</p></div><div class="history-side">${badge(a.status)}<strong>${esc(money(a.payment_amount))}</strong></div></article>`).join('')}</section>` : empty('سابقه خدمتی ثبت نشده است','پس از انجام اولین نوبت، تاریخچه خدمات شما در این بخش نمایش داده می‌شود.');
  }
  function renderProfile() {
    const user = state.data.user || {}; $('#first-name').value = user.first_name || ''; $('#last-name').value = user.last_name || ''; $('#profile-phone').value = user.phone || '';
  }
  function renderCurrentPage() {
    updateUserHeader();
    if (state.page === 'overview') renderOverview();
    if (state.page === 'appointments') renderAppointments();
    if (state.page === 'payments') renderPayments();
    if (state.page === 'wallet') renderWallet();
    if (state.page === 'history') renderHistory();
    if (state.page === 'profile') renderProfile();
  }
  function renderError(error) {
    const message = error instanceof Error ? error.message : 'دریافت اطلاعات حساب ناموفق بود.';
    $('#overview-data').innerHTML = `<div class="error-state"><strong>دریافت اطلاعات حساب انجام نشد</strong><p>${esc(message)}</p><button class="btn btn-outline" data-action="reload-data">تلاش دوباره</button></div>`;
    ['appointments-list','payments-list','wallet-data','history-list'].forEach(id => { const el = document.getElementById(id); if (el) el.innerHTML = `<div class="error-state"><p>${esc(message)}</p><button class="btn btn-outline" data-action="reload-data">تلاش دوباره</button></div>`; });
  }
  async function loadData() {
    $('#overview-data').textContent = 'در حال دریافت اطلاعات حساب…';
    try { state.data = await api.fetchPortalData(); renderCurrentPage(); }
    catch (error) { renderError(error); showToast(error.message || 'دریافت اطلاعات ناموفق بود.', 'error'); }
  }

  function openTopup() { $('#topup-modal').classList.remove('hidden'); $('#topup-amount').focus(); }
  function closeModals() { $$('.modal-backdrop').forEach(el => el.classList.add('hidden')); }
  function askConfirm(message, actionLabel, callback, danger = true) {
    $('#confirm-message').textContent = message; const btn = $('#confirm-action'); btn.textContent = actionLabel; btn.className = `btn ${danger ? 'btn-danger' : 'btn-primary'}`; btn.onclick = async () => { closeModals(); await callback(); }; $('#confirm-modal').classList.remove('hidden');
  }
  async function cancelAppointment(id, button) {
    if (state.busy) return; state.busy = true; setBusy(button, true, 'در حال لغو…');
    try { const result = await api.cancelAppointment(id); showToast(result.detail || 'نوبت با موفقیت لغو شد.'); state.expanded.delete(String(id)); await loadData(); }
    catch (error) { showToast(error.message || 'لغو نوبت انجام نشد.', 'error'); }
    finally { state.busy = false; setBusy(button, false); }
  }
  async function submitReceipt(form) {
    const id = form.dataset.retryForm; const file = form.querySelector('input[type=file]').files[0]; const error = validateReceipt(file); const errorEl = $('.form-error', form); if (error) { errorEl.textContent = error; return; }
    const button = $('button[type=submit]', form); setBusy(button, true, 'در حال ارسال…');
    try { const result = await api.retryReceipt(id, file); showToast(result.detail || 'رسید جدید برای بررسی ارسال شد.'); await loadData(); }
    catch (err) { showToast(err.message || 'ارسال مجدد رسید انجام نشد.', 'error'); setBusy(button, false); }
  }

  document.addEventListener('click', event => {
    const pageButton = event.target.closest('[data-page]');
    if (pageButton) { event.preventDefault(); showPage(pageButton.dataset.page); return; }
    const nav = event.target.closest('.nav-link[data-page]'); if (nav) { showPage(nav.dataset.page); return; }
    const action = event.target.closest('[data-action]'); if (action) {
      const type = action.dataset.action;
      if (type === 'open-topup') openTopup();
      if (type === 'reload-data') loadData();
      if (type === 'toggle-appointment') { const id = String(action.dataset.id); state.expanded.has(id) ? state.expanded.delete(id) : state.expanded.add(id); renderAppointments(); }
      if (type === 'cancel-appointment') { const id = action.dataset.id; askConfirm('آیا برای لغو این نوبت مطمئن هستید؟ این عملیات قابل بازگشت نیست.','تأیید لغو نوبت',() => cancelAppointment(id, action)); }
    }
    const close = event.target.closest('[data-close-modal]'); if (close || event.target.classList.contains('modal-backdrop')) closeModals();
  });
  $('#appointment-tabs').addEventListener('click', event => { const tab = event.target.closest('[data-tab]'); if (!tab) return; state.appointmentTab = tab.dataset.tab; renderAppointments(); });
  document.addEventListener('submit', async event => {
    if (event.target.matches('[data-retry-form]')) { event.preventDefault(); await submitReceipt(event.target); }
  });
  $('#profile-form').addEventListener('submit', async event => {
    event.preventDefault(); const first = $('#first-name').value.trim(); const last = $('#last-name').value.trim(); const errorEl = $('#profile-error');
    if (!first || !last) { errorEl.textContent = 'وارد کردن نام و نام خانوادگی الزامی است.'; return; }
    errorEl.textContent = ''; const button = $('#profile-submit'); setBusy(button, true, 'در حال ذخیره…');
    try { await api.updateProfile({ first_name: first, last_name: last }); showToast('اطلاعات پروفایل ذخیره شد.'); await loadData(); }
    catch (error) { errorEl.textContent = error.message || 'ذخیره اطلاعات انجام نشد.'; showToast(errorEl.textContent, 'error'); }
    finally { setBusy(button, false); }
  });
  $('#topup-form').addEventListener('submit', async event => {
    event.preventDefault(); const amount = Number($('#topup-amount').value); const file = $('#topup-receipt').files[0]; const errorEl = $('#topup-error');
    if (!Number.isFinite(amount) || amount <= 0) { errorEl.textContent = 'مبلغ شارژ باید عددی بزرگ‌تر از صفر باشد.'; return; }
    const fileError = validateReceipt(file); if (fileError) { errorEl.textContent = fileError; return; }
    errorEl.textContent = ''; const button = $('#topup-submit'); setBusy(button, true, 'در حال ثبت…');
    try { const result = await api.topup(amount, file); closeModals(); $('#topup-form').reset(); showToast(result.detail || 'درخواست شارژ ثبت شد و در انتظار بررسی است.'); await loadData(); }
    catch (error) { errorEl.textContent = error.message || 'ثبت درخواست شارژ ناموفق بود.'; showToast(errorEl.textContent, 'error'); }
    finally { setBusy(button, false); }
  });
  async function logout() {
    askConfirm('آیا می‌خواهید از حساب کاربری خارج شوید؟','خروج از حساب',async () => {
      try { await api.logout(); showToast('از حساب کاربری خارج شدید.'); setTimeout(() => { location.assign('index.html'); }, 500); }
      catch (error) { showToast(error.message || 'خروج از حساب انجام نشد.', 'error'); }
    });
  }
  function closeMobileMenu() {
    $('#sidebar').classList.remove('open');
    const trigger = $('#mobile-menu');
    trigger.setAttribute('aria-expanded', 'false');
    trigger.setAttribute('aria-label', 'باز کردن منو');
  }
  function openMobileMenu() {
    const sidebar = $('#sidebar');
    sidebar.classList.add('open');
    const trigger = $('#mobile-menu');
    trigger.setAttribute('aria-expanded', 'true');
    trigger.setAttribute('aria-label', 'بستن منو');
  }
  $('#sidebar-logout').addEventListener('click', logout); $('#mobile-logout').addEventListener('click', logout);
  $('#mobile-menu').addEventListener('click', () => {
    if ($('#sidebar').classList.contains('open')) closeMobileMenu();
    else openMobileMenu();
  });
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape') closeMobileMenu(); });
  document.addEventListener('click', (event) => {
    const sidebar = $('#sidebar');
    const trigger = $('#mobile-menu');
    if (sidebar.classList.contains('open') && !sidebar.contains(event.target) && !trigger.contains(event.target)) closeMobileMenu();
  });
  $('#sidebar').querySelectorAll('[data-page]').forEach(link => link.addEventListener('click', closeMobileMenu));
  $('#notifications-btn').addEventListener('click', () => $('#notification-popover').classList.toggle('hidden'));
  document.addEventListener('keydown', event => { if (event.key === 'Escape') { closeModals(); closeMobileMenu(); } });

  const initialPage = (location.hash || '#overview').slice(1); showPage(initialPage); loadData();
})();
