(() => {
  'use strict';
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
  function setOpen(open, returnFocus = false) {
    wrap.classList.toggle('is-open', open);
    button.setAttribute('aria-expanded', String(open));
    button.innerHTML = open ? 'Close <span aria-hidden="true">×</span>' : 'Menu <span aria-hidden="true">☰</span>';
    if (returnFocus) button.focus();
  }
  button.addEventListener('click', () => setOpen(button.getAttribute('aria-expanded') !== 'true'));
  nav.addEventListener('click', event => {
    if (event.target.closest('a')) setOpen(false);
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && button.getAttribute('aria-expanded') === 'true') setOpen(false, true);
  });
})();
