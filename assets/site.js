(() => {
  'use strict';

  const escapeHTML = value => String(value ?? '').replace(/[&<>'"]/g, character => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;'
  })[character]);

  const articleURL = article => `article.html?pmcid=${encodeURIComponent(article.pmcid)}`;
  const abstractText = article => article.abstractText || article.summary || 'An abstract is not available in the local article index.';
  const abstractId = (article, context) => `${context}-abstract-${String(article.pmcid || article.doi || article.title).replace(/[^a-z0-9_-]/gi, '-')}`;
  const dateLabel = value => {
    if (!value) return 'Recently published';
    const date = new Date(`${value}T00:00:00Z`);
    return Number.isNaN(date.valueOf()) ? value : new Intl.DateTimeFormat('en-US', {
      month: 'long', day: 'numeric', year: 'numeric', timeZone: 'UTC'
    }).format(date);
  };

  const searchToggle = document.getElementById('searchToggle');
  const searchPanel = document.getElementById('searchPanel');
  if (searchToggle && searchPanel) {
    searchToggle.addEventListener('click', () => {
      const isOpen = searchPanel.classList.toggle('open');
      searchToggle.setAttribute('aria-expanded', String(isOpen));
      if (isOpen) searchPanel.querySelector('input')?.focus();
    });
  }

  let articleIndex = [];
  let podcastIndex = {};
  let visibleCount = 18;
  let renderedCount = 0;
  const normalized = value => String(value || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const podcastFor = article => {
    const podcast = podcastIndex[article.pmcid];
    if (article.license && !/^CC BY (3|4)\.0$/.test(article.license) && !(podcast?.aiGenerated && podcast.permissionBasis === 'owner-instruction' && article.contentHash && podcast.sourceHash === article.contentHash)) return null;
    return podcast && (!podcast.sourceHash || podcast.sourceHash === article.contentHash) ? podcast : null;
  };

  const podcastId = (article, context) => `${context}-podcast-${String(article.pmcid || article.doi || article.title).replace(/[^a-z0-9_-]/gi, '-')}`;
  const podcastButton = (article, context) => {
    const podcast = podcastFor(article);
    if (!podcast) return '';
    const playerId = podcastId(article, context);
    return `<button class="podcast-trigger" type="button" data-podcast-target="${escapeHTML(playerId)}" aria-expanded="false" aria-controls="${escapeHTML(playerId)}" aria-label="Listen to the briefing for ${escapeHTML(article.title)}" title="Listen to ${escapeHTML(podcast.title || 'AJPC Briefing')}">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12a7 7 0 0 1 14 0v5a2 2 0 0 1-2 2h-2v-6h3v-1a6 6 0 0 0-12 0v1h3v6H7a2 2 0 0 1-2-2v-5Z"/></svg>
    </button>`;
  };
  const podcastPlayer = (article, context) => {
    const podcast = podcastFor(article);
    if (!podcast) return '';
    const playerId = podcastId(article, context);
    return `<div class="podcast-player" id="${escapeHTML(playerId)}" hidden>
      <div class="podcast-player-label"><strong>${escapeHTML(podcast.title || 'AJPC Briefing')}</strong><span>${escapeHTML(podcast.duration || '')}</span></div>
      <audio controls preload="none" src="${escapeHTML(podcast.audio)}">Your browser does not support audio playback.</audio>
      <a href="${escapeHTML(podcast.audio)}" download>Download MP3</a>
      ${podcast.transcript ? `<a href="${escapeHTML(podcast.transcript)}">Read transcript</a>` : ''}
      ${podcast.aiGenerated ? '<small>AI-generated narration and summary. Read the source article for full context.</small>' : ''}
    </div>`;
  };

  function renderFeatured(article) {
    const featured = document.getElementById('featuredArticle');
    if (!featured || !article) return;
    featured.innerHTML = `
      <div class="lead-copy">
        <div class="kicker">${escapeHTML(article.articleType || 'Featured open-access article')}</div>
        <h1>${escapeHTML(article.title)}</h1>
        <p>${escapeHTML(article.summary || article.abstractText || '')}</p>
        <div class="article-meta">
          <span><strong>${escapeHTML(article.authorsShort || '')}</strong></span>
          <span>Published ${escapeHTML(dateLabel(article.published))}</span>
          <span>${article.volume ? `Volume ${escapeHTML(article.volume)}` : ''}${article.articleNumber ? ` · Article ${escapeHTML(article.articleNumber)}` : ''}</span>
          <span>${escapeHTML(article.license || 'Open access')}</span>
        </div>
        <div class="lead-actions">
          <a class="btn btn-accent" href="${articleURL(article)}">Read on AJPC</a>
          <a class="btn btn-outline" href="#library">Browse all articles</a>
        </div>
      </div>`;
  }

  function renderCurrentIssue(data) {
    const container = document.getElementById('currentIssueThemes');
    const label = document.getElementById('currentIssueLabel');
    const volumeLabel = document.getElementById('volumeLabel');
    if (!container || !Array.isArray(data.articles)) return;
    if (data.currentVolume) {
      if (label) {
        const issueDate = data.currentIssueDate ? new Date(`${data.currentIssueDate}T00:00:00Z`) : null;
        const issueLabel = issueDate && !Number.isNaN(issueDate.valueOf())
          ? ` · ${new Intl.DateTimeFormat('en-US', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(issueDate)}` : '';
        label.textContent = `Volume ${data.currentVolume}${issueLabel}`;
      }
      if (volumeLabel) volumeLabel.textContent = `Volume ${data.currentVolume}`;
    }
    const issueArticles = data.currentVolume ? data.articles.filter(article => String(article.volume || '') === String(data.currentVolume)) : [];
    const themes = data.themeOrder?.length ? data.themeOrder : [...new Set(issueArticles.map(a => a.theme).filter(Boolean))];
    const visibleThemes = themes.length ? themes : ['Current issue papers'];
    container.innerHTML = visibleThemes.map(theme => {
      const papers = issueArticles.filter(article => (article.theme || 'Current issue papers') === theme);
      if (!papers.length) return '';
      return `<section class="theme-section">
        <div class="theme-heading"><h3>${escapeHTML(theme)}</h3><span>${papers.length} ${papers.length === 1 ? 'paper' : 'papers'}</span></div>
        <div class="theme-list">${papers.map(article => {
          const panelId = abstractId(article, 'issue');
          return `
          <article class="theme-paper">
            <div class="paper-title-row"><h4 class="paper-title"><button class="article-title-toggle" type="button" data-abstract-target="${escapeHTML(panelId)}" aria-expanded="false" aria-controls="${escapeHTML(panelId)}">${escapeHTML(article.title)}</button></h4>${podcastButton(article, 'issue')}</div>
            <div class="paper-byline"><strong>${escapeHTML(article.authorsShort || '')}</strong>${escapeHTML(dateLabel(article.published))}</div>
            <span class="paper-arrow" aria-hidden="true">+</span>
            <div class="abstract-preview paper-abstract" id="${escapeHTML(panelId)}" hidden>
              <div class="kicker">Abstract</div>
              <p>${escapeHTML(abstractText(article))}</p>
              <a class="library-link" href="${articleURL(article)}">Open full text on AJPC →</a>
            </div>
            ${podcastPlayer(article, 'issue')}
          </article>`;
        }).join('')}</div>
      </section>`;
    }).join('') || '<p class="feed-status">No current issue articles are indexed yet.</p>';
  }

  function renderLibrary({ append = false } = {}) {
    const grid = document.getElementById('libraryGrid');
    const count = document.getElementById('libraryCount');
    const search = normalized(document.getElementById('librarySearch')?.value || '').trim().replace(/^https?:\/\/(?:dx\.)?doi\.org\//, '');
    const topic = document.getElementById('topicFilter')?.value || '';
    const volume = document.getElementById('volumeFilter')?.value || '';
    const year = document.getElementById('yearFilter')?.value || '';
    const media = document.getElementById('mediaFilter')?.value || '';
    const sort = document.getElementById('sortOrder')?.value || 'newest';
    if (!grid) return;
    if (!append) visibleCount = 18;
    const filtered = articleIndex.filter(article => {
      const haystack = normalized([article.title, article.authorNames?.join(' '), article.authorsShort, article.theme, article.doi, article.pmcid, article.abstractText, article.summary].filter(Boolean).join(' '));
      return (!search || haystack.includes(search)) && (!topic || article.theme === topic)
        && (!volume || String(article.volume) === volume) && (!year || article.published?.startsWith(year))
        && (!media || !!podcastFor(article));
    });
    filtered.sort((a, b) => sort === 'title' ? a.title.localeCompare(b.title) :
      sort === 'oldest' ? (a.published || '').localeCompare(b.published || '') : (b.published || '').localeCompare(a.published || ''));
    if (count) count.textContent = `${filtered.length} ${filtered.length === 1 ? 'article' : 'articles'}`;
    const cards = filtered.slice(append ? renderedCount : 0, visibleCount).map(article => {
      const panelId = abstractId(article, 'library');
      return `
      <article class="library-card">
        <div class="kicker">${escapeHTML(article.theme || article.articleType || 'Article')}</div>
        <div class="library-title-row"><h3><button class="article-title-toggle" type="button" data-abstract-target="${escapeHTML(panelId)}" aria-expanded="false" aria-controls="${escapeHTML(panelId)}">${escapeHTML(article.title)}</button></h3>${podcastButton(article, 'library')}</div>
        <div class="library-meta">${escapeHTML(article.authorsShort || '')}<br>${escapeHTML(dateLabel(article.published))} · ${escapeHTML(article.license || 'Open access')}</div>
        <div class="abstract-preview library-abstract" id="${escapeHTML(panelId)}" hidden>
          <div class="kicker">Abstract</div>
          <p>${escapeHTML(abstractText(article))}</p>
        </div>
        <div class="library-actions">
          <button class="abstract-toggle-link" type="button" data-abstract-target="${escapeHTML(panelId)}" aria-expanded="false" aria-controls="${escapeHTML(panelId)}">Show abstract</button>
          <a class="library-link" href="${articleURL(article)}">Open full text on AJPC →</a>
        </div>
        ${podcastPlayer(article, 'library')}
      </article>`;
    }).join('');
    if (append) grid.insertAdjacentHTML('beforeend', cards);
    else grid.innerHTML = filtered.length ? cards : '<div class="empty-state">No articles match these filters. Try a broader search or reset the filters.</div>';
    renderedCount = Math.min(visibleCount, filtered.length);
    const range = document.getElementById('libraryRange');
    if (range) range.textContent = `Showing ${renderedCount} of ${filtered.length} articles`;
    const more = document.getElementById('loadMoreArticles');
    if (more) more.hidden = renderedCount >= filtered.length;
  }

  document.addEventListener('click', event => {
    const podcastToggle = event.target.closest('[data-podcast-target]');
    if (podcastToggle) {
      const player = document.getElementById(podcastToggle.dataset.podcastTarget || '');
      if (!player) return;
      const expanded = player.hidden;
      player.hidden = !expanded;
      podcastToggle.setAttribute('aria-expanded', String(expanded));
      podcastToggle.classList.toggle('playing', expanded);
      if (!expanded) player.querySelector('audio')?.pause();
      return;
    }
    const toggle = event.target.closest('[data-abstract-target]');
    if (!toggle) return;
    const panelId = toggle.dataset.abstractTarget;
    const panel = panelId ? document.getElementById(panelId) : null;
    if (!panel) return;
    const expanded = panel.hidden;
    panel.hidden = !expanded;
    const article = toggle.closest('article');
    article?.classList.toggle('abstract-open', expanded);
    article?.querySelectorAll(`[data-abstract-target="${CSS.escape(panelId)}"]`).forEach(control => {
      control.setAttribute('aria-expanded', String(expanded));
      if (control.classList.contains('abstract-toggle-link')) control.textContent = expanded ? 'Hide abstract' : 'Show abstract';
    });
  });
  document.addEventListener('play', event => {
    document.querySelectorAll('audio').forEach(player => { if (player !== event.target) player.pause(); });
  }, true);

  function populateTopics() {
    const select = document.getElementById('topicFilter');
    if (!select) return;
    select.value = '';
    const topics = [...new Set(articleIndex.map(a => a.theme).filter(Boolean))].sort();
    topics.forEach(topic => {
      const option = document.createElement('option');
      option.value = topic;
      option.textContent = topic;
      select.appendChild(option);
    });
    select.value = '';
    for (const [id, values, prefix] of [
      ['volumeFilter', [...new Set(articleIndex.map(article => String(article.volume || '')).filter(Boolean))].sort((a, b) => Number(b) - Number(a)), 'Volume '],
      ['yearFilter', [...new Set(articleIndex.map(article => (article.published || '').slice(0, 4)).filter(Boolean))].sort().reverse(), '']
    ]) {
      const filter = document.getElementById(id);
      values.forEach(value => {
        if (!filter) return;
        const option = document.createElement('option');
        option.value = value;
        option.textContent = prefix + value;
        filter.appendChild(option);
      });
    }
  }

  document.getElementById('librarySearch')?.addEventListener('input', renderLibrary);
  document.getElementById('topicFilter')?.addEventListener('change', renderLibrary);
  ['volumeFilter', 'yearFilter', 'mediaFilter', 'sortOrder'].forEach(id => document.getElementById(id)?.addEventListener('change', renderLibrary));
  document.getElementById('loadMoreArticles')?.addEventListener('click', () => {
    visibleCount += 18;
    renderLibrary({ append: true });
  });
  function resetFilters() {
    ['librarySearch', 'topicFilter', 'volumeFilter', 'yearFilter', 'mediaFilter'].forEach(id => {
      const element = document.getElementById(id);
      if (element) element.value = '';
    });
    const sort = document.getElementById('sortOrder');
    if (sort) sort.value = 'newest';
  }
  document.getElementById('resetFilters')?.addEventListener('click', () => { resetFilters(); renderLibrary(); });
  document.getElementById('browseAudio')?.addEventListener('click', () => {
    resetFilters();
    document.getElementById('mediaFilter').value = 'audio';
    openLibrary();
    renderLibrary();
    document.getElementById('library')?.scrollIntoView({ behavior: 'smooth' });
  });
  function openLibrary() {
    const disclosure = document.querySelector('.library-disclosure');
    if (disclosure) disclosure.open = true;
  }
  document.querySelectorAll('a[href="#library"]').forEach(link => link.addEventListener('click', openLibrary));
  if (window.location.hash === '#library') openLibrary();
  window.addEventListener('hashchange', () => {
    if (window.location.hash === '#library') openLibrary();
  });
  document.querySelectorAll('[data-topic]').forEach(link => link.addEventListener('click', () => {
    resetFilters();
    const select = document.getElementById('topicFilter');
    if (select) select.value = link.dataset.topic || '';
    const search = document.getElementById('librarySearch');
    if (search) search.value = '';
    renderLibrary();
  }));

  document.getElementById('globalSearch')?.addEventListener('submit', event => {
    event.preventDefault();
    const value = document.getElementById('globalSearchInput')?.value || '';
    resetFilters();
    const librarySearch = document.getElementById('librarySearch');
    if (librarySearch) librarySearch.value = value;
    const topic = document.getElementById('topicFilter');
    if (topic) topic.value = '';
    openLibrary();
    renderLibrary();
    document.getElementById('library')?.scrollIntoView({ behavior: 'smooth' });
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && searchPanel?.classList.contains('open')) {
      searchPanel.classList.remove('open');
      searchToggle?.setAttribute('aria-expanded', 'false');
      searchToggle?.focus();
    }
  });

  const jobsRoot = document.getElementById('jobsList');
  const jobsStatus = document.getElementById('jobsStatus');
  if (jobsRoot && jobsStatus) {
    fetch('data/jobs.json', { cache: 'no-store' }).then(response => {
      if (!response.ok) throw new Error('Job preview unavailable');
      return response.json();
    }).then(data => {
      const checked = new Date(data.checkedAt);
      const age = Date.now() - checked.valueOf();
      if (!Array.isArray(data.jobs) || Number.isNaN(age) || age > 3 * 86400000 || age < -86400000) throw new Error('Job preview needs a refresh');
      const jobs = data.jobs.filter(job => {
        try { return new URL(job.url).hostname === 'careers.aspconline.org' && new URL(job.url).protocol === 'https:'; } catch { return false; }
      });
      jobsRoot.innerHTML = jobs.map(job => `<article class="job-card"><div><div class="kicker">ASPC Career Center</div><h3><a href="${escapeHTML(job.url)}" target="_blank" rel="noopener noreferrer">${escapeHTML(job.title)}</a></h3><div class="job-meta"><span>${escapeHTML(job.employer)}</span><span>${escapeHTML(job.location)}</span></div></div><a class="job-arrow" href="${escapeHTML(job.url)}" target="_blank" rel="noopener noreferrer" aria-label="View ${escapeHTML(job.title)} on ASPC">↗</a></article>`).join('');
      jobsStatus.textContent = `Preview last checked ${new Intl.DateTimeFormat('en-US', { month: 'long', day: 'numeric', year: 'numeric', timeZone: 'UTC' }).format(checked)}. Confirm availability and apply on ASPC.`;
    }).catch(() => {
      jobsRoot.innerHTML = '';
      jobsStatus.textContent = 'The job preview is being refreshed. Browse current listings directly on the ASPC Career Center.';
    });
  }

  Promise.all([
    fetch('data/articles.json', { cache: 'no-store' }).then(response => {
      if (!response.ok) throw new Error(`Article index returned ${response.status}`);
      return response.json();
    }),
    fetch('data/podcasts.json', { cache: 'no-store' }).then(response => response.ok ? response.json() : {}).catch(() => ({}))
  ])
    .then(([data, podcasts]) => {
      podcastIndex = podcasts || {};
      articleIndex = Array.isArray(data.articles) ? data.articles : [];
      renderFeatured(articleIndex.find(a => a.featured) || articleIndex[0]);
      renderCurrentIssue(data);
      populateTopics();
      renderLibrary();
      const status = document.getElementById('libraryStatus');
      if (status) {
        const updated = data.generatedAt ? new Date(data.generatedAt) : null;
        const label = updated && !Number.isNaN(updated.valueOf())
          ? ` Updated ${new Intl.DateTimeFormat('en-US', { month: 'long', day: 'numeric', year: 'numeric', timeZone: 'UTC' }).format(updated)}.` : '';
        const forthcoming = data.forthcomingVolumes?.length ? ` Includes forthcoming volume ${data.forthcomingVolumes.join(', ')} papers.` : '';
        status.textContent = `${articleIndex.length} open-access articles available from PubMed Central.${label}${forthcoming} Includes CC BY, CC BY-NC, and CC BY-NC-ND articles for this noncommercial site. Noncommercial-licensed full text retains its source XML and uses source-based HTML formatting. See Articles in Press for publisher releases.`;
      }
    })
    .catch(error => {
      console.error(error);
      const featured = document.getElementById('featuredArticle');
      const issue = document.getElementById('currentIssueThemes');
      const grid = document.getElementById('libraryGrid');
      if (featured) featured.innerHTML = '<div class="error-reader">The article library is temporarily unavailable. Please try again shortly.</div>';
      if (issue) issue.innerHTML = '<p class="feed-status">Article feed unavailable.</p>';
      if (grid) grid.innerHTML = '<div class="empty-state">Please try again shortly or <a href="https://www.sciencedirect.com/journal/american-journal-of-preventive-cardiology/issues">browse AJPC on the publisher’s website</a>.</div>';
      const status = document.getElementById('libraryStatus');
      const count = document.getElementById('libraryCount');
      if (status) status.textContent = 'The article library is temporarily unavailable.';
      if (count) count.textContent = 'Unavailable';
    });
})();
