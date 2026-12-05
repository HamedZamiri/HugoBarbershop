/* Hugo customer API client. Access token stays in memory; refresh token is HttpOnly. */
(() => {
  'use strict';
  const base = String(window.HUGO_CONFIG?.apiBase || '/api/v1').replace(/\/+$/, '');
  let accessToken = null;
  let refreshPromise = null;
  const jsonHeaders = { Accept: 'application/json' };

  async function parse(response) {
    let data = {};
    try { data = await response.json(); } catch (_) {}
    if (!response.ok) {
      const error = new Error(data.detail || data.message || `خطای سرور (${response.status})`);
      error.status = response.status;
      error.data = data;
      throw error;
    }
    return data;
  }

  async function refresh() {
    if (!refreshPromise) {
      refreshPromise = fetch(`${base}/auth/customer/refresh/`, {
        method: 'POST', credentials: 'include', headers: jsonHeaders,
      }).then(parse).then(data => {
        accessToken = data.access;
        return data;
      }).catch(error => {
        accessToken = null;
        throw error;
      }).finally(() => { refreshPromise = null; });
    }
    return refreshPromise;
  }

  async function request(path, options = {}, retried = false) {
    const headers = new Headers(options.headers || {});
    headers.set('Accept', 'application/json');
    if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`);
    let body = options.body;
    if (body && !(body instanceof FormData) && typeof body !== 'string') {
      headers.set('Content-Type', 'application/json');
      body = JSON.stringify(body);
    }
    const response = await fetch(`${base}${path}`, {
      ...options, headers, body, credentials: 'include',
    });
    if (response.status === 401 && !retried && !path.includes('/auth/customer/')) {
      try { await refresh(); return request(path, options, true); }
      catch (_) { accessToken = null; }
    }
    return parse(response);
  }

  async function signIn(path, payload) {
    const data = await request(path, { method: 'POST', body: { ...payload, session_cookie: true } });
    accessToken = data.access || null;
    return data;
  }

  async function restore() {
    try { return await refresh(); } catch (_) { return null; }
  }

  async function logout() {
    try { await request('/auth/customer/logout/', { method: 'POST', body: {} }); }
    finally { accessToken = null; }
  }

  window.HugoAPI = { base, request, signIn, restore, logout, setAccessToken: value => { accessToken = value; }, getAccessToken: () => accessToken };
})();
