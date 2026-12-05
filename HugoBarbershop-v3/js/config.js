(() => {
  const localHost = ['localhost','127.0.0.1'].includes(location.hostname);
  window.HUGO_CONFIG = window.HUGO_CONFIG || {};
  window.HUGO_CONFIG.apiBase = window.HUGO_CONFIG.apiBase || (localHost ? `http://${location.hostname}:8000/api/v1` : '/api/v1');
  // Set this to the OAuth 2.0 Web client ID configured for the backend.
  window.HUGO_CONFIG.googleClientId = window.HUGO_CONFIG.googleClientId || '';
})();
