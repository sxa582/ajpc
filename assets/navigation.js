(() => {
  'use strict';
  // Existing article pages share this script; keep their journal navigation on-site.
  document.querySelectorAll('.nav-inner a[href="https://www.sciencedirect.com/journal/american-journal-of-preventive-cardiology/articles-in-press"], .press-panel[href="https://www.sciencedirect.com/journal/american-journal-of-preventive-cardiology/articles-in-press"]').forEach(link => {
    link.href = 'articles-in-press.html';
    link.removeAttribute('target');
    link.removeAttribute('rel');
  });
  // Keep previously generated article and ASPC abstract pages consistent until they are rebuilt.
  document.querySelectorAll('.nav-inner a[href$="videos.html"], footer a[href$="videos.html"]').forEach(link => {
    if (/^video explainers$/i.test((link.textContent || '').trim())) link.textContent = 'Research Explainers';
  });
  document.querySelectorAll('.nav-inner a[href$="briefings.html"], footer a[href$="briefings.html"]').forEach(link => {
    if (/^audio briefings$/i.test((link.textContent || '').trim())) link.textContent = 'AJPC Briefing';
  });
  const nav = document.querySelector('.nav-inner');
  const wrap = nav?.closest('.nav-wrap');
  if (!nav || !wrap) return;
  nav.querySelector('#menuButton')?.remove();
  nav.id = 'primaryNavigation';
  const bar = document.createElement('div');
  bar.className = 'container mobile-nav-bar';
  bar.innerHTML = '<span>Explore AJPC</span><button class="menu-toggle" type="button" aria-expanded="false" aria-controls="primaryNavigation">Menu <span aria-hidden="true">☰</span></button>';
  wrap.prepend(bar);
  wrap.classList.add('nav-enhanced');
  const button = bar.querySelector('button');
  const menus = [...nav.querySelectorAll('.nav-dropdown')];
  menus.forEach(menu => menu.addEventListener('toggle', () => {
    if (menu.open) menus.forEach(other => { if (other !== menu) other.open = false; });
  }));
  function setOpen(open, returnFocus = false) {
    wrap.classList.toggle('is-open', open);
    button.setAttribute('aria-expanded', String(open));
    button.innerHTML = open ? 'Close <span aria-hidden="true">×</span>' : 'Menu <span aria-hidden="true">☰</span>';
    if (returnFocus) button.focus();
  }
  button.addEventListener('click', () => setOpen(button.getAttribute('aria-expanded') !== 'true'));
  nav.addEventListener('click', event => {
    const link = event.target.closest('a');
    if (!link) return;
    if (link.dataset.topic && document.body.dataset.page !== 'index') {
      const target = new URL(link.href);
      target.searchParams.set('topic', link.dataset.topic);
      link.href = target.href;
    }
    menus.forEach(menu => { menu.open = false; });
    setOpen(false);
  });
  document.addEventListener('click', event => {
    if (!nav.contains(event.target)) menus.forEach(menu => { menu.open = false; });
  });
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    const openMenu = menus.find(menu => menu.open);
    if (openMenu) {
      openMenu.open = false;
      openMenu.querySelector('summary').focus();
    } else if (button.getAttribute('aria-expanded') === 'true') setOpen(false, true);
  });
  if (document.body.dataset.page === 'index') {
    const sections = ['current-issue', 'library', 'interviews', 'topics', 'jobs'].map(id => document.getElementById(id)).filter(Boolean);
    function selectSection(id) {
      nav.querySelectorAll('a[aria-current]').forEach(link => link.removeAttribute('aria-current'));
      const link = nav.querySelector(`a[href="#${id}"]`);
      link?.setAttribute('aria-current', 'location');
      menus.forEach(menu => menu.classList.toggle('is-active', !!menu.querySelector('a[aria-current]') || (id === 'topics' && !menu.classList.contains('journal-dropdown'))));
    }
    function updateSelection() {
      const passed = sections.filter(section => section.getBoundingClientRect().top <= 120);
      selectSection(passed.at(-1)?.id || 'current-issue');
    }
    let scheduled = false;
    window.addEventListener('scroll', () => {
      if (!scheduled) {
        scheduled = true;
        requestAnimationFrame(() => { scheduled = false; updateSelection(); });
      }
    }, {passive:true});
    window.addEventListener('hashchange', () => {
      const id = window.location.hash.slice(1);
      if (sections.some(section => section.id === id)) selectSection(id);
    });
    updateSelection();
  } else {
    menus.forEach(menu => menu.classList.toggle('is-active', !!menu.querySelector('a[aria-current]')));
  }
})();

 
// The shared navigation is also present in generated article and abstract pages.
// Load our first-party consent/analytics module without rewriting those pages.
(() => {
  if (typeof window === 'undefined' || !['ajpcardio.com', 'www.ajpcardio.com'].includes(window.location.hostname)) return;
  if (!document.currentScript?.src || document.getElementById('ajpcAnalyticsScript')) return;
  const script = document.createElement('script');
  script.id = 'ajpcAnalyticsScript';
  script.src = new URL('analytics.js?v=1', document.currentScript.src).href;
  document.head.appendChild(script);
})();
