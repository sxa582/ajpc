(() => {
  'use strict';
  const sidebar = document.querySelector('.issue-sidebar');
  if (!sidebar) return;
  const desktop = window.matchMedia('(min-width: 1051px)');
  const navigation = document.querySelector('.nav-wrap');
  let previousY = window.scrollY;
  let offset = 68;
  let scheduled = false;

  function update() {
    scheduled = false;
    const currentY = window.scrollY;
    if (!desktop.matches) {
      sidebar.style.removeProperty('--sidebar-top');
      offset = 68;
    } else {
      const upper = (navigation?.getBoundingClientRect().height || 52) + 16;
      const lower = Math.min(upper, window.innerHeight - sidebar.getBoundingClientRect().height - 16);
      // Tall sidebars travel with the page until their bottom or top reaches
      // the viewport edge. All content uses the document's single scroll area.
      offset = Math.max(lower, Math.min(upper, offset + previousY - currentY));
      sidebar.style.setProperty('--sidebar-top', `${Math.round(offset)}px`);
    }
    previousY = currentY;
  }
  function schedule() {
    if (!scheduled) { scheduled = true; requestAnimationFrame(update); }
  }
  window.addEventListener('scroll', schedule, {passive:true});
  window.addEventListener('resize', schedule, {passive:true});
  desktop.addEventListener('change', schedule);
  if ('ResizeObserver' in window) new ResizeObserver(schedule).observe(sidebar);
  sidebar.addEventListener('toggle', schedule, true);
  update();
})();

 
// Avoid loading X's third-party timeline before a visitor opens recent posts.
(() => {
  const posts = document.getElementById('xRecentPosts');
  if (!posts) return;
  function loadTimeline() {
    if (!posts.open || document.getElementById('ajpcXWidgets')) return;
    const script = document.createElement('script');
    script.id = 'ajpcXWidgets';
    script.async = true;
    script.src = 'https://platform.twitter.com/widgets.js';
    script.addEventListener('error', () => script.remove(), {once:true});
    document.head.appendChild(script);
  }
  posts.addEventListener('toggle', loadTimeline);
  loadTimeline();
})();
