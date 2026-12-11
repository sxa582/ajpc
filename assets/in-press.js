(() => {
  'use strict';
  const list = document.getElementById('rss-articles');
  const input = document.getElementById('rss-search');
  const count = document.getElementById('rss-count');
  const more = document.getElementById('rss-show-more');
  const controls = document.getElementById('rss-controls');
  if (!list || !input || !count || !more || !controls) return;
  const rows = [...list.querySelectorAll('.rss-article')];
  const search = rows.map(row => row.textContent.toLocaleLowerCase());
  const pageSize = 20;
  let limit = pageSize;
  function render() {
    const query = input.value.trim().toLocaleLowerCase();
    const matches = rows.filter((row, i) => search[i].includes(query));
    const visible = new Set(matches.slice(0, limit));
    rows.forEach(row => { row.hidden = !visible.has(row); });
    count.textContent = matches.length
      ? 'Showing ' + Math.min(limit, matches.length) + ' of ' + matches.length + (query ? ' matching articles' : ' articles')
      : 'No matching articles. Try another title, author or volume.';
    more.hidden = limit >= matches.length;
    more.textContent = 'Show ' + Math.min(pageSize, Math.max(0, matches.length - limit)) + ' more articles';
  }
  input.addEventListener('input', () => { limit = pageSize; render(); });
  more.addEventListener('click', () => {
    const previous = rows.filter(row => !row.hidden).length;
    limit += pageSize;
    render();
    // The button moves below the newly revealed records; return focus to the first new title.
    const firstNew = rows.filter(row => !row.hidden)[previous]?.querySelector('h3');
    if (firstNew) { firstNew.tabIndex = -1; firstNew.focus({preventScroll: true}); firstNew.scrollIntoView({block: 'nearest'}); }
  });
  controls.hidden = false;
  render();
})();
