(() => {
  'use strict';
  const root = document.getElementById('videoList');
  const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  Promise.all(['articles','videos'].map(name => fetch(`data/${name}.json`,{cache:'no-store'}).then(response => {
    if (!response.ok) throw new Error('Video catalogue unavailable');
    return response.json();
  }))).then(([index,catalog]) => {
    const articles = new Map(index.articles.map(a => [a.pmcid,a]));
    const videos = catalog.videos.filter(v => window.AJPCArticleUtils.allowsVideo(articles.get(v.pmcid),v)
      && /^assets\/videos\/[A-Za-z0-9_-]+\.jpg$/.test(v.poster));
    document.getElementById('videoCount').textContent = `${videos.length} research ${videos.length === 1 ? 'explainer' : 'explainers'}`;
    root.innerHTML = videos.map(v => {
      const a = articles.get(v.pmcid);
      return `<article class="video-explainer-card" id="${v.pmcid === 'PMC13329393' ? 'featured-explainer' : `video-${escape(v.pmcid)}`}">
        <div class="video-frame"><video controls poster="${escape(v.poster)}" preload="none" playsinline aria-label="${escape(v.title)} research explainer" src="${escape(v.video)}">Your browser does not support embedded video. <a href="${escape(v.video)}">Download the MP4</a>.</video><p class="video-load-error" role="status" hidden>Video playback is unavailable. Try the download link or read the source article.</p></div>
        <div class="video-explainer-copy"><div class="kicker">${escape(a.theme)} · ${escape(v.duration)} · Volume ${escape(a.volume)}</div>
          <h2>${escape(v.title)}</h2><h3>${escape(a.title)}</h3><p class="video-authors">${escape(a.authorsShort)}</p>
          <p>A visual companion to the source paper. Read the full article for its methods, results, and limitations.</p>
          <div class="video-actions"><a class="btn btn-accent" href="${window.AJPCArticleUtils.articlePath(v.pmcid)}">Read the full article</a><a class="btn btn-outline" href="${escape(v.video)}" download>Download video</a></div>
        </div></article>`;
    }).join('') || '<p>No research explainers are currently available.</p>';
    const pmcid = new URLSearchParams(location.search).get('pmcid');
    const target = pmcid === 'PMC13329393' ? 'featured-explainer' : `video-${pmcid}`;
    if (/^PMC\d+$/.test(pmcid || '')) document.getElementById(target)?.scrollIntoView({behavior:'instant',block:'start'});
  }).catch(() => {
    document.getElementById('videoCount').textContent = 'Temporarily unavailable';
    root.innerHTML = '<p class="empty-state">The research explainer library could not be loaded. Please refresh, or <a href="https://github.com/sxa582/ajpc/releases/tag/ajpc-explainers">download the published videos</a>.</p>';
  });
  root.addEventListener('play', event => root.querySelectorAll('video').forEach(v => {if (v !== event.target) v.pause();}),true);
  root.addEventListener('error', event => {
    if (event.target.tagName === 'VIDEO') {
      event.target.closest('.video-frame').querySelector('.video-load-error').hidden = false;
    }
  },true);
})();
