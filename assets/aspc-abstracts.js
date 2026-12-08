/* The congress collection is independent of the PMC article library. */
(() => {
  'use strict';
  const search = document.getElementById('aspcSearch');
  if (!search) return;
  const type = document.getElementById('aspcType');
  const area = document.getElementById('aspcArea');
  const list = document.getElementById('aspcList');
  const count = document.getElementById('aspcCount');
  const previous = document.getElementById('aspcPrevious');
  const next = document.getElementById('aspcNext');
  const paging = document.getElementById('aspcPage');
  const pageSize = 12;
  let entries = [];
  let page = 0;
  const params = new URLSearchParams(location.search);
  search.value = params.get('q') || '';
  const normalize = value => String(value || '').normalize('NFKC').toLowerCase().replace(/\s+/g, ' ').trim();
  function node(tag, text, className) {
    const result = document.createElement(tag);
    result.textContent = text;
    if (className) result.className = className;
    return result;
  }
  function render() {
    const query = normalize(search.value);
    const code = /^(s|cr)\s*\d+$/i.test(query) ? query.replace(/\s/g, '') : '';
    const terms = query.split(' ').filter(Boolean);
    const selected = entries.filter(entry => (!type.value || entry.type === type.value)
      && (!area.value || (entry.therapeuticArea || 'Not specified') === area.value)
      && (code ? normalize(entry.id) === code : terms.every(term => entry.search.includes(term))));
    page = Math.max(0, Math.min(page, Math.ceil(selected.length / pageSize) - 1));
    list.replaceChildren();
    for (const entry of selected.slice(page * pageSize, (page + 1) * pageSize)) {
      const row = node('article', '', 'aspc-row');
      row.append(node('span', `${entry.number} · ${entry.type}`, 'aspc-tag'));
      const heading = node('h3', '');
      const link = node('a', entry.title);
      link.href = entry.url;
      heading.append(link);
      row.append(heading, node('p', entry.correspondingAuthor.split(',')[0], 'aspc-author'),
        node('p', entry.therapeuticArea || 'Therapeutic area not specified', 'aspc-meta'));
      list.append(row);
    }
    if (!selected.length) list.append(node('p', 'No abstracts match your search. Try another term or clear the filters.'));
    count.textContent = `${selected.length} ${selected.length === 1 ? 'abstract' : 'abstracts'}`;
    paging.textContent = selected.length ? `${page * pageSize + 1}–${Math.min((page + 1) * pageSize, selected.length)} of ${selected.length}` : '';
    previous.disabled = page === 0;
    next.disabled = (page + 1) * pageSize >= selected.length;
    const state = new URLSearchParams();
    if (search.value.trim()) state.set('q', search.value.trim());
    if (type.value) state.set('type', type.value);
    if (area.value) state.set('area', area.value);
    history.replaceState(null, '', location.pathname + (state.size ? `?${state}` : '') + location.hash);
  }
  function resetPage() { page = 0; render(); }
  search.addEventListener('input', resetPage);
  type.addEventListener('change', resetPage);
  area.addEventListener('change', resetPage);
  document.getElementById('aspcClear').addEventListener('click', () => { search.value = ''; type.value = ''; area.value = ''; resetPage(); });
  previous.addEventListener('click', () => { page--; render(); list.scrollIntoView({block: 'start'}); });
  next.addEventListener('click', () => { page++; render(); list.scrollIntoView({block: 'start'}); });
  fetch('data/aspc/2025/index.json').then(response => {
    if (!response.ok) throw new Error('Could not load congress abstracts');
    return response.json();
  }).then(data => {
    entries = data.map(entry => ({...entry, search: normalize([entry.id, entry.number, entry.title, entry.correspondingAuthor, entry.therapeuticArea, entry.text].join(' '))}));
    const areas = [...new Set(entries.map(entry => entry.therapeuticArea || 'Not specified'))].sort();
    for (const value of areas) { const option = node('option', value); option.value = value; area.append(option); }
    if ([...type.options].some(option => option.value === params.get('type'))) type.value = params.get('type');
    if (areas.includes(params.get('area'))) area.value = params.get('area');
    document.getElementById('aspcStatus').textContent = '152 scientific abstracts · 23 case reports';
    render();
  }).catch(() => {
    count.textContent = 'Catalogue unavailable';
    document.getElementById('aspcStatus').textContent = 'Please reload to search the catalogue. You can also browse the complete abstract directory below.';
  });
})();
