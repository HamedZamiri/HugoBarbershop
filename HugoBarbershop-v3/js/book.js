/* Live customer booking and card-transfer receipt flow. */
(() => {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const fa = v => String(v).replace(/\d/g, d => '۰۱۲۳۴۵۶۷۸۹'[d]);
  const money = v => `${new Intl.NumberFormat('fa-IR').format(Number(v || 0))} تومان`;
  const state = { service:null, barber:null, date:null, slot:null, services:[], barbers:[], days:[], timezone:'Asia/Tehran', slots:[], settings:{}, wallet:0, appointment:null };
  const box = group => $(`[data-group="${group}"]`);
  const sum = key => $(`[data-sum="${key}"]`);
  const result = $('[data-booking-result]');
  function message(group, text) { box(group).innerHTML = `<p class="bk-note">${esc(text)}</p>`; }
  function dateInTimezone(offset) {
    const parts = new Intl.DateTimeFormat('en-CA', { timeZone:state.timezone, year:'numeric', month:'2-digit', day:'2-digit' }).formatToParts(new Date());
    const p = Object.fromEntries(parts.map(x => [x.type,x.value]));
    const d = new Date(Date.UTC(+p.year, +p.month-1, +p.day+offset));
    return `${d.getUTCFullYear()}-${String(d.getUTCMonth()+1).padStart(2,'0')}-${String(d.getUTCDate()).padStart(2,'0')}`;
  }
  function dateLabel(value, options) { return new Intl.DateTimeFormat('fa-IR', {...options,timeZone:state.timezone}).format(new Date(`${value}T12:00:00Z`)); }
  function renderServices() {
    box('service').innerHTML = state.services.map(service => `<button class="opt" type="button" data-key="${service.id}" aria-pressed="${state.service?.id===service.id}"><span class="top"><span>${esc(service.description || 'خدمات هوگو')}</span><span>${money(service.price)}</span></span><strong>${esc(service.name)}</strong><small>${fa(service.duration_minutes)} دقیقه</small></button>`).join('') || '<p class="bk-note">در حال حاضر خدمتی برای رزرو وجود ندارد.</p>';
  }
  function renderBarbers() {
    box('barber').innerHTML = state.barbers.map(barber => `<button class="opt opt--barber" type="button" data-key="${barber.id}" aria-pressed="${state.barber?.id===barber.id}"><div class="photo cut">${barber.image_url ? `<img src="${esc(barber.image_url)}" alt="${esc(barber.name)}" loading="lazy">` : ''}</div><strong>${esc(barber.name)}</strong><small>آرایشگر هوگو</small></button>`).join('') || '<p class="bk-note">آرایشگر فعالی ثبت نشده است.</p>';
  }
  function renderDates() {
    box('date').innerHTML = state.days.map(day => `<button class="opt opt--date" type="button" data-date="${day}" aria-pressed="${state.date===day}"><small>${esc(dateLabel(day,{weekday:'long'}))}</small><strong>${esc(dateLabel(day,{day:'numeric'}))}</strong><small>${esc(dateLabel(day,{month:'short'}))}</small></button>`).join('');
  }
  function renderSlots() {
    box('time').innerHTML = state.slots.map((slot,index) => {
      const time = new Intl.DateTimeFormat('fa-IR',{timeZone:state.timezone,hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(slot.starts_at));
      return `<button class="opt opt--time" type="button" data-slot="${index}" aria-pressed="${state.slot===slot.starts_at}"><strong>${esc(time)}</strong></button>`;
    }).join('') || '<p class="bk-note">برای این تاریخ ساعت آزادی وجود ندارد.</p>';
  }
  function renderSummary() {
    if (sum('service')) sum('service').textContent = state.service?.name || '—';
    if (sum('barber')) sum('barber').textContent = state.barber?.name || '—';
    if (sum('dur')) sum('dur').textContent = state.service ? `${fa(state.service.duration_minutes)} دقیقه` : '—';
    if (sum('price')) sum('price').textContent = state.service ? money(state.service.price) : '—';
    if (sum('when')) {
      const time = state.slot ? new Intl.DateTimeFormat('fa-IR',{timeZone:state.timezone,hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(state.slot)) : '';
      sum('when').textContent = state.date ? dateLabel(state.date,{weekday:'long',year:'numeric',month:'long',day:'numeric'}) + (time ? ` — ${time}` : '') : '—';
    }
    const done = [state.service,state.barber,state.date,state.slot].filter(Boolean).length;
    $$('[data-bar] i').forEach((el,index) => el.classList.toggle('on',index < done));
  }
  async function loadAvailability() {
    state.slot = null; state.slots = []; renderSummary();
    if (!state.service || !state.barber || !state.date) { message('time','ابتدا خدمت، آرایشگر و تاریخ را انتخاب کنید.'); return; }
    message('time','در حال بررسی ساعت‌های آزاد…');
    try {
      const query = new URLSearchParams({ date:state.date, service_id:state.service.id, barber_id:state.barber.id });
      const data = await HugoAPI.request(`/availability/?${query}`);
      state.slots = Array.isArray(data.slots) ? data.slots : [];
      renderSlots();
    } catch (error) { message('time',error.message || 'دریافت ساعت‌های آزاد ناموفق بود.'); }
  }
  async function init() {
    try {
      message('service','در حال دریافت خدمات…'); message('barber','در حال دریافت آرایشگران…');
      const [services,barbers,settings,wallet] = await Promise.all([
        HugoAPI.request('/services/'), HugoAPI.request('/barbers/'), HugoAPI.request('/settings/public/'), HugoAPI.request('/wallet/'),
      ]);
      state.services = Array.isArray(services) ? services : (services.results || []);
      state.barbers = Array.isArray(barbers) ? barbers : [];
      state.settings = settings || {}; state.wallet = Number(wallet.balance || 0);
      state.timezone = settings.timezone || 'Asia/Tehran';
      state.days = Array.from({length:30},(_,index) => dateInTimezone(index));
      const depositOption = $('[data-deposit-option]');
      if (depositOption && settings.deposit_mode && settings.deposit_mode !== 'disabled') depositOption.hidden = false;
      $('[data-wallet-hint]').textContent = `موجودی کیف پول شما: ${money(state.wallet)}`;
      renderServices(); renderBarbers(); renderDates();
      const params = new URLSearchParams(location.search);
      state.service = state.services.find(x => String(x.id) === params.get('service')) || null;
      state.barber = state.barbers.find(x => String(x.id) === params.get('barber')) || null;
      renderServices(); renderBarbers(); renderSummary();
      message('time','ابتدا خدمت، آرایشگر و تاریخ را انتخاب کنید.');
    } catch (error) {
      message('service',error.message || 'دریافت خدمات ناموفق بود.');
      message('barber','اطلاعات آرایشگران دریافت نشد.');
      message('date','اتصال به سامانه رزرو برقرار نشد.');
      message('time','لطفاً اتصال سرور را بررسی و صفحه را تازه‌سازی کنید.');
    }
  }
  box('service').addEventListener('click', event => {
    const button = event.target.closest('[data-key]'); if (!button) return;
    state.service = state.services.find(x => String(x.id) === button.dataset.key) || null;
    state.date = null; state.slot = null; state.slots = []; renderServices(); renderDates(); renderSummary(); message('time','ابتدا تاریخ را انتخاب کنید.');
  });
  box('barber').addEventListener('click', event => {
    const button = event.target.closest('[data-key]'); if (!button) return;
    state.barber = state.barbers.find(x => String(x.id) === button.dataset.key) || null;
    state.date = null; state.slot = null; state.slots = []; renderBarbers(); renderDates(); renderSummary(); message('time','ابتدا تاریخ را انتخاب کنید.');
  });
  box('date').addEventListener('click', event => {
    const button = event.target.closest('[data-date]'); if (!button) return;
    state.date = button.dataset.date; renderDates(); loadAvailability(); renderSummary();
  });
  box('time').addEventListener('click', event => {
    const button = event.target.closest('[data-slot]'); if (!button) return;
    const slot = state.slots[Number(button.dataset.slot)]; if (!slot) return;
    state.slot = slot.starts_at; renderSlots(); renderSummary();
  });
  async function createBooking() {
    if (!state.service || !state.barber || !state.date || !state.slot) {
      result.textContent = 'لطفاً خدمت، آرایشگر، تاریخ و ساعت را انتخاب کنید.'; return;
    }
    const method = $('[data-payment-method]').value;
    const option = $('[data-payment-option]').value;
    const buttons = $$('[data-submit-booking]'); buttons.forEach(button => { button.disabled = true; });
    result.textContent = 'در حال ثبت نوبت…';
    try {
      const appointment = await HugoAPI.request('/appointments/', { method:'POST', body: {
        service_id:state.service.id, barber_id:state.barber.id, starts_at:state.slot,
        customer_note:$('[data-customer-note]').value.trim(), payment_method:method, payment_option:option,
      } });
      state.appointment = appointment;
      if (method === 'card_transfer' && appointment.payment_status === 'pending') {
        $('[data-receipt-panel]').hidden = false;
        result.textContent = `نوبت شماره ${fa(appointment.id)} ثبت شد. مبلغ ${money(appointment.payment_amount)} را کارت‌به‌کارت و تصویر رسید را ارسال کنید. وضعیت نوبت: در انتظار بررسی پرداخت.`;
      } else {
        $('[data-receipt-panel]').hidden = true;
        result.textContent = `نوبت شماره ${fa(appointment.id)} با موفقیت ثبت شد. وضعیت پرداخت: ${appointment.payment_status_display || appointment.payment_status}.`;
      }
      buttons.forEach(button => { button.hidden = true; });
    } catch (error) {
      result.textContent = error.message || 'ثبت نوبت انجام نشد.';
      if (error.status === 409) { state.slot = null; renderSummary(); await loadAvailability(); }
    } finally { buttons.forEach(button => { if (!state.appointment) button.disabled = false; }); }
  }
  async function uploadReceipt() {
    if (!state.appointment?.id) return;
    const file = $('[data-booking-receipt]').files[0];
    if (!file) { $('[data-receipt-result]').textContent = 'ابتدا تصویر رسید را انتخاب کنید.'; return; }
    const body = new FormData(); body.append('receipt', file);
    const button = $('[data-upload-receipt]'); button.disabled = true;
    try {
      const data = await HugoAPI.request(`/appointments/${state.appointment.id}/payment/receipt/`, { method:'POST', body });
      $('[data-receipt-result]').textContent = data.detail || 'رسید برای بررسی ارسال شد.';
      $('[data-receipt-panel]').querySelector('input').disabled = true;
      button.hidden = true;
    } catch (error) { $('[data-receipt-result]').textContent = error.message || 'ارسال رسید ناموفق بود.'; button.disabled = false; }
  }
  document.addEventListener('click', event => {
    if (event.target.closest('[data-submit-booking]')) createBooking();
    if (event.target.closest('[data-upload-receipt]')) uploadReceipt();
  });
  init();
})();
