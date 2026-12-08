/* Shared, local-only return paths for article-library browsing. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.AJPCBrowseState = factory();
})(typeof window === 'undefined' ? globalThis : window, () => {
  'use strict';
  const fields = {q:'librarySearch', topic:'topicFilter', volume:'volumeFilter', year:'yearFilter', format:'mediaFilter', sort:'sortOrder'};
  const resultLimit = value => Number.isInteger(Number(value)) ? Math.max(18, Math.min(100000, Number(value))) : 18;
  function libraryPath(values, limit = 18) {
    const params = new URLSearchParams();
    for (const key of Object.keys(fields)) {
      const value = String(values[key] || '');
      if (value && !(key === 'sort' && value === 'newest')) params.set(key, value);
    }
    if (resultLimit(limit) > 18) params.set('limit', resultLimit(limit));
    return `index.html${params.size ? `?${params}` : ''}#library`;
  }
  function safeReturnPath(value) {
    if (typeof value !== 'string' || !/^index\.html(?:\?[^#]*)?#library$/.test(value)) return null;
    try {
      const url = new URL(value, 'https://ajpc.invalid/');
      if (url.origin !== 'https://ajpc.invalid' || url.pathname !== '/index.html' || url.hash !== '#library') return null;
      return libraryPath(Object.fromEntries(Object.keys(fields).map(key => [key, url.searchParams.get(key) || ''])), url.searchParams.get('limit') || 18);
    } catch { return null; }
  }
  function remember(storage, path, y, now = Date.now()) {
    if (!safeReturnPath(path) || !Number.isFinite(y) || y < 0) return;
    try { storage?.setItem(`ajpc-library:${path}`, JSON.stringify({y, at:now})); } catch { /* Browsing still works without storage. */ }
  }
  function position(storage, path, now = Date.now()) {
    try {
      const state = JSON.parse(storage?.getItem(`ajpc-library:${path}`) || 'null');
      return state && Number.isFinite(state.y) && state.y >= 0 && Number.isFinite(state.at)
        && now >= state.at && now - state.at < 86400000 ? state.y : null;
    } catch { return null; }
  }
  return {fields, resultLimit, libraryPath, safeReturnPath, remember, position};
});
