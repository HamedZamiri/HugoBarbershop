/* Hugo Barbershop — home page: typed words, scissors line, sticky trim sequence */
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;

  // typed words
  const box = $('.type__word');
  if (box && !reduce) {
    const words = box.dataset.words.split('|'), out = box.firstElementChild;
    let w = 0, c = 0, del = false;
    const step = () => {
      const word = words[w];
      c += del ? -1 : 1;
      out.textContent = word.slice(0, c);
      let wait = del ? 70 : 130;
      if (!del && c === word.length) { del = true; wait = 1500; }
      else if (del && c === 0) { del = false; w = (w + 1) % words.length; wait = 300; }
      setTimeout(step, wait);
    };
    step();
  }

  // scissors travel along the line while the section crosses the screen
  const sec = $('.scissor'), line = $('.scissor__line');
  // trim sequence
  const wrap = $('[data-trim]');
  const title = $('[data-trim-title]'), img = $('[data-trim-img]');
  const tabs = $$('.trim__tabs button');
  const TEXT = ['پیش از برش.\nنیت.', 'فرم.\nقبل از هر چیز.', 'جزئیات.\nخط‌به‌خط.', 'پرداخت.\nبی‌نقص.'];
  const FX = [[6, .6, 1.1], [3, .75, 1.06], [1, .9, 1.03], [0, 1, 1]];
  let stage = -1;
  const setStage = i => {
    if (i === stage) return;
    stage = i;
    title.textContent = TEXT[i];
    tabs.forEach((t, k) => t.setAttribute('aria-pressed', String(k === i)));
    const [b, br, z] = FX[i];
    img.style.setProperty('--b', b + 'px'); img.style.setProperty('--br', br); img.style.setProperty('--z', z);
  };
  tabs.forEach((t, i) => t.addEventListener('click', () => {
    const r = wrap.getBoundingClientRect();
    const span = wrap.offsetHeight - innerHeight;
    scrollTo({ top: scrollY + r.top + (i + .5) / 4 * span, behavior: reduce ? 'auto' : 'smooth' });
  }));

  const onScroll = () => {
    if (sec && line) {
      const r = sec.getBoundingClientRect();
      line.style.setProperty('--p', clamp((innerHeight * .9 - r.top) / (innerHeight * .6)).toFixed(3));
    }
    if (wrap) {
      const r = wrap.getBoundingClientRect();
      const p = clamp(-r.top / (wrap.offsetHeight - innerHeight));
      setStage(Math.min(3, Math.floor(p * 4)));
    }
  };
  addEventListener('scroll', onScroll, { passive: true });
  addEventListener('resize', onScroll);
  setStage(0); onScroll();
})();
