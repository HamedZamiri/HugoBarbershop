/* Hugo Barbershop — shared behaviour: mobile menu, live time, scroll progress, reveal */
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const fa = v => String(v).replace(/\d/g, d => '۰۱۲۳۴۵۶۷۸۹'[d]);

  // mobile menu
  const burger = $('.burger'), menu = $('#menu');
  if (burger && menu) {
    const set = open => {
      burger.setAttribute('aria-expanded', String(open));
      menu.classList.toggle('open', open);
      document.body.style.overflow = open ? 'hidden' : '';
    };
    burger.addEventListener('click', () => set(burger.getAttribute('aria-expanded') !== 'true'));
    $$('a', menu).forEach(a => a.addEventListener('click', () => set(false)));
    addEventListener('keydown', e => { if (e.key === 'Escape') set(false); });
  }

  // live local time (visitor's clock, Persian digits)
  const clock = $('[data-time]');
  const tick = () => { if (clock) clock.textContent = new Date().toLocaleTimeString('fa-IR', { hour: '2-digit', minute: '2-digit', hour12: false }); };
  tick(); setInterval(tick, 30000);

  // page scroll progress pill
  const pct = $('[data-pct]'), bar = $('.progress progress');
  const update = () => {
    const max = document.documentElement.scrollHeight - innerHeight;
    const p = max > 0 ? Math.round(scrollY / max * 100) : 0;
    if (pct) pct.textContent = fa(p) + '٪';
    if (bar) bar.value = p;
  };
  addEventListener('scroll', update, { passive: true }); update();

  // reveal on scroll
  const items = $$('.rv');
  if ('IntersectionObserver' in window) {
    const io = new IntersectionObserver(es => es.forEach(e => {
      if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); }
    }), { threshold: 0.12 });
    items.forEach(el => io.observe(el));
  } else items.forEach(el => el.classList.add('in'));
})();
