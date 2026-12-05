/* Customer profile: live account, appointments, wallet and receipts. */
(() => {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const fa = value => String(value ?? '').replace(/\d/g, d => '۰۱۲۳۴۵۶۷۸۹'[d]);
  const money = value => `${new Intl.NumberFormat('fa-IR').format(Number(value || 0))} تومان`;
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const dateTime = value => new Intl.DateTimeFormat('fa-IR', { dateStyle: 'full', timeStyle: 'short', timeZone: 'Asia/Tehran' }).format(new Date(value));
  const statusText = { pending: 'در انتظار تأیید', confirmed: 'تأییدشده', rejected: 'ردشده', cancelled: 'لغوشده', completed: 'انجام‌شده', no_show: 'عدم مراجعه' };
  const paymentText = { pending: 'در انتظار پرداخت / بررسی', paid: 'پرداخت‌شده', failed: 'پرداخت ناموفق', expired: 'مهلت پرداخت پایان یافته', refunded: 'بازپرداخت‌شده', not_required: 'پرداخت لازم نیست' };
  const toast = $('[data-toast]');
  let appointments = [];
  let toastTimer;
  const notify = message => {
    if (!toast) return;
    toast.textContent = message; toast.classList.add('show');
    clearTimeout(toastTimer); toastTimer = setTimeout(() => toast.classList.remove('show'), 3000);
  };
  const active = a => ['pending', 'confirmed'].includes(a.status);
  const cancelButton = a => active(a) ? `<button class="btn btn--line btn--sm" type="button" data-cancel-appointment="${a.id}">درخواست لغو نوبت</button>` : '';

  function renderReceiptPanel(a) {
    if (a.payment_method !== 'card_transfer') return '';
    const attempts = (Array.isArray(a.payment_attempts) ? [...a.payment_attempts] : [])
      .sort((x, y) => Number(x.attempt_number || 0) - Number(y.attempt_number || 0));
    if (!attempts.length) return '';
    const latest = attempts[attempts.length - 1];
    const retryDeadline = a.payment_deadline ? new Date(a.payment_deadline) : null;
    const deadlineOpen = retryDeadline && Number.isFinite(retryDeadline.getTime()) && retryDeadline.getTime() > Date.now();
    const attemptCount = Number(a.receipt_attempts || attempts.length);
    const canRetry = active(a) && a.payment_status === 'pending' && latest.status === 'rejected' && attemptCount < 3 && deadlineOpen;
    const labels = { pending: 'در انتظار بررسی', approved: 'تأیید شده', rejected: 'رد شده' };
    const history = attempts.map(item => `<li class="receipt-attempt receipt-attempt--${esc(item.status)}"><span>ارسال ${fa(item.attempt_number)}: ${esc(labels[item.status] || item.status)}</span>${item.rejection_reason ? `<small>دلیل رد: ${esc(item.rejection_reason)}</small>` : ''}</li>`).join('');
    let action = '';
    if (canRetry) {
      action = `<form class="receipt-retry-form" data-retry-receipt-form="${a.id}"><p class="receipt-retry-deadline">مهلت ارسال مجدد تا ${esc(dateTime(a.payment_deadline))} است.</p><label>تصویر رسید جدید (JPG / PNG / WEBP)<input type="file" name="receipt" accept="image/jpeg,image/png,image/webp" required></label><button class="btn btn--sm" type="submit">ارسال مجدد رسید</button><p class="receipt-retry-message" data-retry-receipt-message role="status"></p></form>`;
    } else if (latest.status === 'rejected' && attemptCount >= 3) {
      action = `<p class="receipt-retry-terminal">هر سه رسید رد شده‌اند و این نوبت به‌صورت خودکار لغو شده است.</p>`;
    } else if (latest.status === 'rejected' && a.status === 'cancelled') {
      action = `<p class="receipt-retry-expired">این نوبت لغو شده و امکان ارسال رسید جدید وجود ندارد.</p>`;
    } else if (latest.status === 'rejected' && attemptCount < 3) {
      action = `<p class="receipt-retry-expired">${deadlineOpen ? 'امکان ارسال مجدد در وضعیت فعلی وجود ندارد.' : 'مهلت ارسال مجدد به پایان رسیده است.'}</p>`;
    } else if (latest.status === 'pending') {
      action = '<p class="receipt-retry-pending">رسید شما ارسال شده و منتظر بررسی آرایشگاه است.</p>';
    }
    return `<section class="receipt-review-panel"><strong>تاریخچه رسیدهای پرداخت</strong><ol>${history}</ol>${action}</section>`;
  }

  function renderAppointmentDetails(a) {
    return `<div class="appointment-details-content">
      <div class="appointment-extra"><div><strong>آرایشگر</strong><span>${esc(a.barber_name || 'تعیین‌نشده')}</span></div><div><strong>مبلغ</strong><span>${money(a.payment_amount)}</span></div><div><strong>وضعیت پرداخت</strong><span>${esc(paymentText[a.payment_status] || a.payment_status)}</span></div><div><strong>مدت خدمت</strong><span>${fa(a.duration_snapshot || '—')} دقیقه</span></div>${a.customer_note ? `<p>توضیحات شما: ${esc(a.customer_note)}</p>` : ''}</div>
      ${a.cancellation_reason ? `<p class="appointment-cancellation-reason"><strong>علت لغو:</strong> ${esc(a.cancellation_reason)}</p>` : ''}
      ${renderReceiptPanel(a)}
    </div>`;
  }

  function renderAppointmentCard(a) {
    const needsReceiptAction = a.payment_method === 'card_transfer' && Array.isArray(a.payment_attempts) && a.payment_attempts.at(-1)?.status === 'rejected' && a.status !== 'cancelled';
    return `<article class="appointment-card" data-appointment="${a.id}">
      <img class="appointment-image" src="images/profile/haircut.jpg" alt="خدمت رزرو شده">
      <div class="appointment-info"><div class="appointment-status"><i></i>${esc(statusText[a.status] || a.status)}</div>
      <h3>${esc(a.service_name_snapshot || a.service || 'خدمت')}</h3>
      <p class="appointment-time">${esc(dateTime(a.starts_at))}</p>
      <p class="appointment-card-payment">${esc(paymentText[a.payment_status] || a.payment_status)}${needsReceiptAction ? ' · نیازمند ارسال مجدد رسید' : ''}</p>
      <div class="appointment-card-actions"><button class="btn btn--line btn--sm" type="button" data-toggle-appointment-details aria-expanded="false">مشاهده جزئیات</button>${cancelButton(a)}</div>
      <div class="appointment-details" hidden>${renderAppointmentDetails(a)}</div></div></article>`;
  }

  function renderHistoryCard(a) {
    return `<article class="history-appointment-card" data-appointment="${a.id}">
      <div class="history-appointment-summary"><div><strong>${esc(a.service_name_snapshot || a.service || 'خدمت')}</strong><span>${esc(dateTime(a.starts_at))}</span></div><span class="history-appointment-status history-appointment-status--${esc(a.status)}">${esc(statusText[a.status] || a.status)}</span></div>
      ${a.status === 'cancelled' && a.cancellation_reason ? `<p class="appointment-cancellation-reason"><strong>علت لغو:</strong> ${esc(a.cancellation_reason)}</p>` : ''}
      <details class="history-appointment-details"><summary>مشاهده جزئیات نوبت</summary>${renderAppointmentDetails(a)}</details>
    </article>`;
  }

  function renderAppointments() {
    const now = Date.now();
    const future = appointments.filter(a => active(a) && new Date(a.starts_at).getTime() >= now).sort((a,b) => new Date(a.starts_at)-new Date(b.starts_at));
    $('[data-total-bookings]').textContent = fa(appointments.length);
    $('[data-upcoming-count]').textContent = fa(future.length);
    const upcoming = $('[data-upcoming-list]');
    upcoming.innerHTML = future.length ? future.map(renderAppointmentCard).join('') : '<p class="lead">در حال حاضر نوبت آینده‌ای ثبت نشده است.</p>';
    const history = $('[data-history-list]');
    const ordered = [...appointments].filter(a => !future.some(item => item.id === a.id)).sort((a,b) => new Date(b.starts_at)-new Date(a.starts_at));
    history.innerHTML = ordered.length ? ordered.map(renderHistoryCard).join('') : '<p class="lead">هنوز سابقه نوبتی در حساب شما ثبت نشده است.</p>';
  }
  async function loadProfile() {
    const [user, list, wallet] = await Promise.all([
      HugoAPI.request('/auth/me/'), HugoAPI.request('/appointments/mine/'), HugoAPI.request('/wallet/'),
    ]);
    appointments = Array.isArray(list) ? list : (list.results || []);
    const fullName = `${user.first_name || ''} ${user.last_name || ''}`.trim() || 'مشتری هوگو';
    $$('[data-user-name]').forEach(node => node.textContent = fullName);
    $$('[data-user-email]').forEach(node => node.textContent = user.phone || '');
    $('[data-wallet-balance]').textContent = money(wallet.balance);
    $('[data-wallet-title]').textContent = `موجودی: ${money(wallet.balance)}`;
    $('[data-wallet-description]').textContent = 'درخواست‌های شارژ از طریق رسید کارت‌به‌کارت و پس از بررسی مدیر ثبت می‌شوند.';
    const form = $('[data-profile-form]');
    form.elements.first_name.value = user.first_name || '';
    form.elements.last_name.value = user.last_name || '';
    form.elements.phone.value = user.phone || '';
    renderAppointments();
    loadWalletHistory();
  }

  async function loadWalletHistory() {
    const target = $('[data-wallet-history]');
    try {
      const [transactions, topups] = await Promise.all([
        HugoAPI.request('/wallet/transactions/'), HugoAPI.request('/wallet/topups/mine/'),
      ]);
      const tx = Array.isArray(transactions) ? transactions : (transactions.results || []);
      const requests = Array.isArray(topups) ? topups : (topups.results || []);
      const rows = [
        ...tx.map(item => ({ date:item.created_at, title:item.transaction_type_display || item.transaction_type, amount:item.amount, state:'ثبت‌شده', kind:'تراکنش' })),
        ...requests.map(item => ({ date:item.created_at, title:'درخواست شارژ کیف پول', amount:item.amount, state:item.status === 'approved' ? 'تأییدشده' : item.status === 'rejected' ? `رد شده: ${item.rejection_reason || ''}` : 'در انتظار بررسی', kind:'شارژ' })),
      ].sort((a,b) => new Date(b.date)-new Date(a.date));
      target.innerHTML = rows.length ? rows.map(item => `<article class="history-item"><div class="history-name"><strong>${esc(item.title)}</strong><span>${esc(item.kind)} · ${esc(item.state)}</span></div><time>${esc(dateTime(item.date))}</time><strong>${money(item.amount)}</strong></article>`).join('') : '<p class="lead">هنوز تراکنش یا درخواست شارژی ثبت نشده است.</p>';
    } catch (error) { target.innerHTML = `<p class="lead">دریافت گردش مالی ممکن نشد: ${esc(error.message)}</p>`; }
  }

  $$('[data-edit-profile]').forEach(button => button.addEventListener('click', () => $('[data-profile-dialog]')?.showModal()));
  $('[data-save-profile]')?.addEventListener('click', async () => {
    const form = $('[data-profile-form]');
    if (!form.reportValidity()) return;
    try {
      await HugoAPI.request('/auth/me/', { method: 'PATCH', body: {
        first_name: form.elements.first_name.value.trim(), last_name: form.elements.last_name.value.trim(),
      } });
      $('[data-profile-dialog]').close(); await loadProfile(); notify('اطلاعات پروفایل ذخیره شد.');
    } catch (error) { notify(error.message || 'ذخیره اطلاعات انجام نشد.'); }
  });

  document.addEventListener('click', async event => {
    const detailsToggle = event.target.closest('[data-toggle-appointment-details]');
    if (detailsToggle) {
      const details = detailsToggle.closest('.appointment-info')?.querySelector('.appointment-details');
      if (details) {
        const willOpen = details.hidden;
        details.hidden = !willOpen;
        detailsToggle.setAttribute('aria-expanded', String(willOpen));
        detailsToggle.textContent = willOpen ? 'بستن جزئیات' : 'مشاهده جزئیات';
      }
    }
    const cancel = event.target.closest('[data-cancel-appointment]');
    if (cancel) {
      if (!confirm('آیا برای لغو این نوبت مطمئن هستید؟')) return;
      cancel.disabled = true;
      try {
        await HugoAPI.request(`/appointments/${cancel.dataset.cancelAppointment}/cancel/`, { method: 'POST', body: {} });
        await loadProfile(); notify('نوبت با موفقیت لغو شد.');
      } catch (error) { notify(error.message || 'لغو نوبت انجام نشد.'); cancel.disabled = false; }
    }
    if (event.target.closest('[data-logout]')) $('[data-logout-dialog]')?.showModal();
    if (event.target.closest('[data-confirm-logout]')) {
      try { await HugoAPI.logout(); location.assign('index.html'); }
      catch (_) { location.assign('login.html'); }
    }
    if (event.target.closest('[data-open-topup]')) $('[data-topup-dialog]')?.showModal();
    if (event.target.closest('[data-close-topup]')) $('[data-topup-dialog]')?.close();
    const notification = event.target.closest('.notification-button');
    if (notification) {
      const panel = $('#notification-panel');
      if (panel) { panel.hidden = !panel.hidden; notification.setAttribute('aria-expanded', String(!panel.hidden)); }
    }
  });

  document.addEventListener('submit', async event => {
    const form = event.target.closest('[data-retry-receipt-form]');
    if (!form) return;
    event.preventDefault();
    const file = form.elements.receipt.files[0];
    const message = form.querySelector('[data-retry-receipt-message]');
    const button = form.querySelector('button[type="submit"]');
    if (!file) { if (message) message.textContent = 'ابتدا تصویر رسید جدید را انتخاب کنید.'; return; }
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
      if (message) message.textContent = 'فرمت فایل باید JPG، PNG یا WEBP باشد.';
      return;
    }
    const body = new FormData();
    body.append('receipt', file);
    button.disabled = true;
    if (message) message.textContent = 'در حال ارسال رسید…';
    try {
      const result = await HugoAPI.request(`/appointments/${form.dataset.retryReceiptForm}/payment/receipt/`, { method: 'POST', body });
      if (message) message.textContent = result.detail || 'رسید جدید با موفقیت ارسال شد.';
      await loadProfile();
      notify('رسید جدید برای بررسی ارسال شد.');
    } catch (error) {
      if (message) message.textContent = error.message || 'ارسال مجدد رسید انجام نشد.';
      button.disabled = false;
    }
  });

  $('[data-topup-form]')?.addEventListener('submit', async event => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!form.reportValidity()) return;
    const body = new FormData();
    body.append('amount', form.elements.amount.value);
    body.append('receipt', form.elements.receipt.files[0]);
    const message = $('[data-topup-message]');
    try {
      const result = await HugoAPI.request('/wallet/topups/', { method: 'POST', body });
      message.textContent = result.detail || 'درخواست شارژ ثبت شد و در انتظار بررسی است.';
      form.reset(); await loadProfile();
    } catch (error) { message.textContent = error.message || 'ثبت درخواست شارژ ناموفق بود.'; }
  });

  loadProfile().catch(error => {
    notify(error.message || 'دریافت اطلاعات حساب ناموفق بود.');
    if (error.status === 401) location.assign('login.html?next=' + encodeURIComponent('customer-profile.html'));
  });
})();
