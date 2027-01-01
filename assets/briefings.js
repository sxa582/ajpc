(() => {
  'use strict';
  const utils = window.AJPCArticleUtils;
  const escape = value => String(value ?? '').replace(/[&<>"']/g, character => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character]));
  const normalize = value => String(value || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const byId = id => document.getElementById(id);
  const subscription = byId('podcastSubscription');
  if (subscription) {
    fetch('podcast.xml', {method:'HEAD',cache:'no-store'}).then(response => {
      if (response.ok) subscription.hidden = false;
    }).catch(() => {});
  }
  let episodes = [];
  let visible = 18;

  function selected() {
    const query = normalize(byId('briefingSearch').value).trim().replace(/^https?:\/\/(?:dx\.)?doi\.org\//, '');
    const topic = byId('briefingTopic').value;
    const volume = byId('briefingVolume').value;
    const year = byId('briefingYear').value;
    const sort = byId('briefingSort').value;
    const filtered = episodes.filter(({article:a}) => (!topic || a.theme === topic) && (!volume || String(a.volume) === volume)
      && (!year || a.published?.startsWith(year)) && (!query || normalize([a.title, a.authorNames?.join(' '), a.authorsShort, a.pmcid, a.doi, a.theme].join(' ')).includes(query)));
    filtered.sort((a,b) => sort === 'title' ? a.article.title.localeCompare(b.article.title)
      : sort === 'oldest' ? (a.article.published || '').localeCompare(b.article.published || '')
      : (b.article.published || '').localeCompare(a.article.published || '') || a.article.title.localeCompare(b.article.title));
    return filtered;
  }

  function render(reset = true) {
    if (reset) visible = 18;
    const filtered = selected();
    byId('briefingCount').textContent = `${filtered.length} ${filtered.length === 1 ? 'briefing' : 'briefings'}`;
    byId('briefingRange').textContent = `Showing ${Math.min(visible, filtered.length)} of ${filtered.length}`;
    byId('moreBriefings').hidden = visible >= filtered.length;
    // Re-rendering filters pauses the previous results instead of playing hidden audio.
    byId('briefingList').querySelectorAll('audio').forEach(audio => audio.pause());
    byId('briefingList').innerHTML = filtered.slice(0, visible).map(({article:a, recording:r}) => {
      const authors = a.authorNames?.length ? a.authorNames.slice(0,3).join(', ') + (a.authorNames.length > 3 ? ', et al.' : '') : a.authorsShort || '';
      const citation = [(a.published || '').slice(0,4), a.volume].filter(Boolean).join(';') + (a.articleNumber ? ':' + a.articleNumber : '');
      return `<article class="briefing-episode" id="briefing-${escape(a.pmcid)}">
        <div class="briefing-episode-copy"><div class="briefing-episode-meta"><span class="article-kind" data-kind="${escape(a.articleType)}">${escape(a.articleType || 'Article')}</span><span>${escape(r.duration || '')}</span></div>
          <h2><a href="article.html?pmcid=${encodeURIComponent(a.pmcid)}">${escape(a.title)}</a></h2><p class="episode-authors">${escape(authors)}</p>
          <p class="episode-citation"><cite>AJPC.</cite> ${escape(citation)}<span>${escape(a.theme || '')}</span></p>
        </div>
        <div class="briefing-episode-player"><span class="episode-recording-label">Article briefing</span>
          <audio controls preload="none" aria-label="Audio briefing: ${escape(a.title)}" src="${escape(r.audio)}"></audio>
          <div class="episode-links"><a href="${utils.articlePath(a.pmcid)}">Read article <span aria-hidden="true">→</span></a><a class="episode-download" href="${escape(r.audio)}" download>Download MP3</a></div>
          <p class="episode-audio-error" role="status" hidden></p>
        </div>
      </article>`;
    }).join('') || '<div class="empty-state">No briefings match your filters. Try a broader search or clear the filters.</div>';
  }

  for (const id of ['briefingSearch','briefingTopic','briefingVolume','briefingYear','briefingSort']) {
    byId(id).addEventListener(id === 'briefingSearch' ? 'input' : 'change', () => render());
  }
  byId('clearBriefings').addEventListener('click', () => {
    for (const id of ['briefingSearch','briefingTopic','briefingVolume','briefingYear']) byId(id).value = '';
    byId('briefingSort').value = 'newest';render();byId('briefingSearch').focus();
  });
  byId('moreBriefings').addEventListener('click', () => { visible += 18;render(false); });
  document.addEventListener('play', event => document.querySelectorAll('audio').forEach(audio => { if (audio !== event.target) audio.pause(); }), true);
  document.addEventListener('error', event => {
    if (event.target.tagName !== 'AUDIO') return;
    const panel = event.target.closest('.briefing-episode-player');
    if (!panel) return;
    event.target.hidden = true;panel.querySelector('.episode-download').hidden = true;
    const message = panel.querySelector('.episode-audio-error');message.textContent = 'Audio is temporarily unavailable. You can still read the source article.';message.hidden = false;
  }, true);

  Promise.all(['articles','podcasts'].map(name => fetch(`data/${name}.json`, {cache:'no-store'}).then(response => {
    if (!response.ok) throw new Error('Briefing library unavailable');
    return response.json();
  }))).then(([index, recordings]) => {
    episodes = index.articles.filter(article => utils.allowsRecording(article, recordings[article.pmcid])).map(article => ({article, recording:recordings[article.pmcid]}));
    const options = (id, values, label = value => value) => values.forEach(value => {
      const option = document.createElement('option');option.value = value;option.textContent = label(value);byId(id).appendChild(option);
    });
    options('briefingTopic', [...new Set(episodes.map(e=>e.article.theme).filter(Boolean))].sort());
    options('briefingVolume', [...new Set(episodes.map(e=>String(e.article.volume || '')).filter(Boolean))].sort((a,b)=>Number(b)-Number(a)), value => `Volume ${value}${index.forthcomingVolumes?.includes(value) ? ' · forthcoming' : ''}`);
    options('briefingYear', [...new Set(episodes.map(e=>(e.article.published || '').slice(0,4)).filter(Boolean))].sort().reverse());
    const query = new URLSearchParams(window.location.search);
    byId('briefingSearch').value = query.get('pmcid') || query.get('q') || '';
    byId('briefingStatus').textContent = 'Listen here, download an MP3, or open the full source paper. Briefings supplement the paper and are for education, not personal medical advice.';
    byId('briefingTotal').textContent = `${episodes.length} article briefings`;
    render();
  }).catch(() => {
    byId('briefingTotal').textContent = 'Audio briefings';byId('briefingCount').textContent = 'Temporarily unavailable';
    byId('briefingStatus').textContent = 'The briefing library could not be loaded. Please refresh to try again.';
    byId('briefingList').innerHTML = '<p class="empty-state">You can still <a href="index.html#library">browse the article library</a>.</p>';
    byId('moreBriefings').hidden = true;
  });
})();
