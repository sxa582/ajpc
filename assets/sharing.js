(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    root.AJPCSharing = api;
    const canonical = document.querySelector('link[rel="canonical"]')?.href;
    const title = document.querySelector('meta[name="citation_title"]')?.content || document.querySelector('h1')?.textContent;
    if (canonical && title) api.update(document, title, canonical);
  }
})(typeof window === 'undefined' ? globalThis : window, () => {
  'use strict';
  function links(title, url) {
    const canonical = new URL(url);
    if (!['https:', 'http:'].includes(canonical.protocol) || canonical.username || canonical.password) throw new Error('Invalid sharing URL');
    canonical.search = ''; canonical.hash = '';
    const clean = String(title || '').replace(/\s+/g, ' ').trim();
    let short = '', weight = 0;
    for (const character of clean) {
      const cost = character.codePointAt(0) <= 0x10ff ? 1 : 2;
      if (weight + cost > 230) {
        short = (short.includes(' ') ? short.slice(0, short.lastIndexOf(' ')) : short).trimEnd() + '…';
        break;
      }
      short += character; weight += cost;
    }
    return {
      email: `mailto:?subject=${encodeURIComponent(clean)}&body=${encodeURIComponent(clean + '\r\n\r\n' + canonical.href)}`,
      x: `https://x.com/intent/tweet?${new URLSearchParams({text:short, url:canonical.href})}`,
      linkedin: `https://www.linkedin.com/sharing/share-offsite/?${new URLSearchParams({url:canonical.href})}`
    };
  }
  function update(document, title, url) {
    const panel = document.getElementById('articleShare');
    if (!panel) return;
    const urls = links(title, url);
    panel.querySelectorAll('[data-share]').forEach(link => { link.href = urls[link.dataset.share]; });
    panel.hidden = false;
  }
  return {links, update};
});
