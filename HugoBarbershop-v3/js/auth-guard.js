/* Route guard for the customer static frontend. */
(() => {
  'use strict';
  const root = document.documentElement;
  const loginUrl = new URL('../login.html', document.currentScript?.src || location.href).href;
  const accountUrl = new URL('../customer-profile.html', document.currentScript?.src || location.href).href;
  const needsAuth = document.querySelector('meta[name="requires-auth"]');
  const guestOnly = document.querySelector('meta[name="guest-only"]');
  if (!needsAuth && !guestOnly) return;
  root.style.visibility = 'hidden';
  const safeNext = value => {
    try { const u = new URL(value || '', location.href); return u.origin === location.origin ? u.href : null; }
    catch (_) { return null; }
  };
  window.HugoAPI.restore().then(session => {
    const signedIn = !!session?.access;
    if (needsAuth && !signedIn) {
      const next = location.pathname + location.search + location.hash;
      location.replace(loginUrl + '?next=' + encodeURIComponent(next));
      return;
    }
    if (guestOnly && signedIn) {
      location.replace(safeNext(new URLSearchParams(location.search).get('next')) || accountUrl);
      return;
    }
    root.style.visibility = '';
  });
})();
