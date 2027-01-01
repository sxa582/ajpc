(() => {
  'use strict';

  const escapeHTML = value => String(value ?? '').replace(/[&<>'"]/g, character => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;'
  })[character]);

  const browsing = window.AJPCBrowseState;
  const libraryValues = () => Object.fromEntries(Object.entries(browsing?.fields || {}).map(([key, id]) => [key, document.getElementById(id)?.value || '']));
  const libraryReturnPath = () => browsing?.libraryPath(libraryValues(), visibleCount);
  const articleURL = (article, context) => `${window.AJPCArticleUtils.articlePath(article.pmcid)}${context === 'library' && browsing ? `?return=${encodeURIComponent(libraryReturnPath())}` : ''}`;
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
    return window.AJPCArticleUtils.allowsRecording(article, podcast) ? podcast : null;
  };

  const podcastId = (article, context) => `${context}-podcast-${String(article.pmcid || article.doi || article.title).replace(/[^a-z0-9_-]/gi, '-')}`;
  const podcastButton = (article, context) => {
    const podcast = podcastFor(article);
    if (!podcast) return '';
    const playerId = podcastId(article, context);
    return `<button class="podcast-trigger" type="button" data-podcast-target="${escapeHTML(playerId)}" data-podcast-title="${escapeHTML(article.title)}" aria-expanded="false" aria-controls="${escapeHTML(playerId)}" aria-label="Listen to the briefing for ${escapeHTML(article.title)}" title="Listen to ${escapeHTML(podcast.title || 'AJPC Briefing')}">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12a7 7 0 0 1 14 0v5a2 2 0 0 1-2 2h-2v-6h3v-1a6 6 0 0 0-12 0v1h3v6H7a2 2 0 0 1-2-2v-5Z"/></svg>
    </button>`;
  };
  const podcastPlayer = (article, context) => {
    const podcast = podcastFor(article);
    if (!podcast) return '';
    const playerId = podcastId(article, context);
    return `<div class="podcast-player" id="${escapeHTML(playerId)}" hidden>
      <div class="podcast-player-label"><strong>${escapeHTML(podcast.title || 'AJPC Briefing')}</strong><span>${escapeHTML(podcast.duration || '')}</span></div>
      <audio controls preload="none" aria-label="Audio briefing: ${escapeHTML(article.title)}" src="${escapeHTML(podcast.audio)}">Your browser does not support audio playback.</audio>
      <p class="source-note podcast-playback-status" role="status" hidden></p>
      <a href="${escapeHTML(podcast.audio)}" download>Download MP3</a>
      <small>Read the source article for full context.</small>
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

  let issueArticles = [];
  let issueData = null;
  let visibleIssues = [];
  let selectedIssueVolume = '';
  let issueType = '';
  let issueExpanded = false;
  const initialIssueCount = 8;
  const issueMonth = value => {
    const date = value ? new Date(`${value}T00:00:00Z`) : null;
    return date && !Number.isNaN(date.valueOf())
      ? new Intl.DateTimeFormat('en-US', {month:'long', year:'numeric', timeZone:'UTC'}).format(date) : '';
  };
  const typeLabels = { 'Research Article':'Research', 'Review Article':'Reviews', 'Editorial':'Editorials', 'Brief Report':'Brief reports', 'Discussion':'Discussion', 'Letter':'Letters' };
  const arrowIcon = '<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="m9 5 7 7-7 7"/></svg>';
  const playIcon = '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="m8 5 11 7-11 7Z"/></svg>';
  const pauseIcon = '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 5h4v14H7Zm7 0h4v14h-4Z"/></svg>';
  const byline = article => article.authorNames?.length
    ? article.authorNames.slice(0, 3).join(', ') + (article.authorNames.length > 3 ? ', et al.' : '')
    : article.authorsShort || '';

  function renderIssueRows({displayOnly = false} = {}) {
    const container = document.getElementById('currentIssueThemes');
    if (!container) return;
    const topic = document.getElementById('issueTopicFilter')?.value || '';
    const papers = issueArticles.filter(article => (!issueType || (article.articleType || 'Article') === issueType) && (!topic || article.theme === topic));
    document.querySelectorAll('[data-issue-type]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.issueType === issueType)));
    const status = document.getElementById('issueResultCount');
    if (status) status.textContent = papers.length === issueArticles.length ? `${papers.length} ${papers.length === 1 ? 'paper' : 'papers'}` : `${papers.length} of ${issueArticles.length} papers`;
    container.classList.toggle('issue-expanded', issueExpanded);
    const more = document.getElementById('showIssueArticles');
    if (more) {
      more.hidden = papers.length <= initialIssueCount;
      more.textContent = issueExpanded ? 'Show fewer articles' : `Show all ${papers.length} ${typeLabels[issueType] === 'Research' ? 'research articles' : 'articles'}`;
      more.setAttribute('aria-expanded', String(issueExpanded));
    }
    if (displayOnly) {
      if (!issueExpanded) container.querySelectorAll(`.theme-paper:nth-of-type(n+${initialIssueCount + 1}) audio`).forEach(audio => audio.pause());
      return;
    }
    container.innerHTML = papers.map(article => {
      const panelId = abstractId(article, 'issue');
      const year = (article.issueDate || article.published || '').slice(0, 4);
      const assignedIssue = issueMonth(article.issueDate) || issueMonth(visibleIssues.find(issue => issue.volume === selectedIssueVolume)?.date);
      const citation = [year, article.volume].filter(Boolean).join(';') + (article.articleNumber ? `:${article.articleNumber}` : '');
      const open = /^CC BY(?:-NC(?:-ND)?)? (?:3|4)\.0$/.test(article.license || '');
      return `<article class="theme-paper">
        <span class="article-kind" data-kind="${escapeHTML(article.articleType || 'Article')}">${escapeHTML(article.articleType || 'Article')}</span>
        <div class="paper-title-row"><h3 class="paper-title"><a href="${articleURL(article)}">${escapeHTML(article.title)}</a></h3>${podcastButton(article, 'issue')}</div>
        <p class="paper-byline">${escapeHTML(byline(article))}</p>
        <div class="paper-publication"><div class="paper-citation"><span><cite>AJPC.</cite> ${escapeHTML(citation)}</span>
          ${assignedIssue ? `<span class="paper-issue-date">Issue: ${escapeHTML(assignedIssue)}</span>` : ''}
          ${open ? '<span class="open-access"><svg class="icon" viewBox="0 0 16 20" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M5 8V5a3 3 0 0 1 6 0"/><rect x="3" y="8" width="10" height="9" rx="1"/><path d="M8 11v3"/></svg>Open access</span>' : ''}</div>
          <div class="paper-row-actions"><button class="abstract-toggle-link" type="button" data-abstract-target="${escapeHTML(panelId)}" aria-expanded="false" aria-controls="${escapeHTML(panelId)}">Show abstract</button><a class="view-article" href="${articleURL(article)}">View article ${arrowIcon}</a></div>
        </div>
        <div class="abstract-preview paper-abstract" id="${escapeHTML(panelId)}" hidden><div class="kicker">Abstract</div><p>${escapeHTML(abstractText(article))}</p><a class="library-link" href="${articleURL(article)}">Read the full article →</a></div>
        ${podcastPlayer(article, 'issue')}
      </article>`;
    }).join('') || '<div class="empty-state">No articles match these issue filters. <button class="text-link" data-issue-reset type="button">Reset issue filters</button></div>';
  }

  function renderCurrentIssue(data) {
    const container = document.getElementById('currentIssueThemes');
    if (!container || !Array.isArray(data.articles)) return;
    issueData = data;
    const volumes = new Map();
    for (const article of data.articles) {
      const volume = String(article.volume || '');
      if (!/^\d+$/.test(volume)) continue;
      const date = article.issueDate || (volume === String(data.currentVolume) ? data.currentIssueDate : '');
      if (!volumes.has(volume) || (!volumes.get(volume).date && date)) volumes.set(volume, {volume, date});
    }
    const allIssues = [...volumes.values()].sort((a,b) => Number(a.volume) - Number(b.volume));
    if (!allIssues.length) {
      container.innerHTML = '<p class="feed-status">No issue-indexed articles are available yet.</p>';
      return;
    }
    let currentIndex = allIssues.findIndex(issue => issue.volume === String(data.currentVolume));
    if (currentIndex < 0) currentIndex = allIssues.length - 1;
    const start = Math.max(0, Math.min(currentIndex - 1, allIssues.length - 4));
    visibleIssues = allIssues.slice(start, start + 4);
    const current = allIssues[currentIndex];
    const buttons = document.getElementById('issueVolumeFilters');
    if (buttons) buttons.innerHTML = visibleIssues.map(issue => {
      const month = issueMonth(issue.date) || `Volume ${issue.volume}`;
      const currentLabel = issue.volume === current.volume ? 'Current · ' : '';
      return `<button type="button" data-issue-volume="${escapeHTML(issue.volume)}" aria-pressed="${issue.volume === current.volume}" aria-controls="currentIssueThemes"><span>${escapeHTML(month)}</span><small>${escapeHTML(currentLabel + (issue.date ? 'Volume ' + issue.volume : ''))}</small></button>`;
    }).join('');
    selectIssue(current.volume);
    renderFeaturedBriefing();
  }

  function selectIssue(volume) {
    const issue = visibleIssues.find(candidate => candidate.volume === volume);
    if (!issue || !issueData) return;
    const container = document.getElementById('currentIssueThemes');
    container?.querySelectorAll('audio').forEach(audio => audio.pause());
    selectedIssueVolume = issue.volume;
    issueExpanded = false;
    const month = issueMonth(issue.date);
    const label = document.getElementById('currentIssueLabel');
    if (label) label.textContent = `Volume ${issue.volume}${month ? ` · ${month}` : ''}`;
    const heroDate = document.getElementById('heroIssueDate');
    if (heroDate) heroDate.textContent = [month, `Volume ${issue.volume}`].filter(Boolean).join(' / ');
    const heroLabel = document.getElementById('heroIssueLabel');
    if (heroLabel) heroLabel.textContent = issue.volume === String(issueData.currentVolume) ? 'Current issue' : 'Selected issue';
    document.querySelectorAll('[data-issue-volume]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.issueVolume === issue.volume)));
    issueArticles = issueData.articles.filter(article => String(article.volume || '') === issue.volume);
    const articleOrder = ['Research Article','Review Article','Brief Report','Editorial','Discussion','Letter'];
    issueArticles.sort((a,b) => {
      const rank = article => articleOrder.includes(article.articleType) ? articleOrder.indexOf(article.articleType) : 100;
      return rank(a) - rank(b) || (b.published || '').localeCompare(a.published || '') || String(a.articleNumber || '').localeCompare(String(b.articleNumber || ''), undefined, {numeric:true});
    });
    const types = [...new Set(issueArticles.map(article => article.articleType || 'Article'))];
    const preferred = Object.keys(typeLabels);
    types.sort((a,b) => (preferred.includes(a) ? preferred.indexOf(a) : 100) - (preferred.includes(b) ? preferred.indexOf(b) : 100) || a.localeCompare(b));
    issueType = types.includes('Research Article') ? 'Research Article' : '';
    const filters = document.getElementById('issueTypeFilters');
    if (filters) filters.innerHTML = [...types, ''].map(type => `<button type="button" data-issue-type="${escapeHTML(type)}" aria-pressed="${String(type === issueType)}" aria-controls="currentIssueThemes">${escapeHTML(typeLabels[type] || type || 'All articles')} (${type ? issueArticles.filter(article => (article.articleType || 'Article') === type).length : issueArticles.length})</button>`).join('');
    const topicFilter = document.getElementById('issueTopicFilter');
    if (topicFilter) {
      const topics = [...new Set(issueArticles.map(article => article.theme).filter(Boolean))].sort();
      topicFilter.innerHTML = '<option value="">All topics</option>' + topics.map(topic => `<option value="${escapeHTML(topic)}">${escapeHTML(topic)}</option>`).join('');
      topicFilter.value = '';
    }
    renderIssueRows();
  }

  document.getElementById('issueVolumeFilters')?.addEventListener('click', event => {
    const button = event.target.closest('[data-issue-volume]');
    if (button && button.dataset.issueVolume !== selectedIssueVolume) selectIssue(button.dataset.issueVolume);
  });

  document.getElementById('issueTypeFilters')?.addEventListener('click', event => {
    const button = event.target.closest('[data-issue-type]');
    if (!button) return;
    issueType = button.dataset.issueType || '';
    issueExpanded = false;
    renderIssueRows();
  });
  document.getElementById('issueTopicFilter')?.addEventListener('change', () => { issueExpanded = false; renderIssueRows(); });
  document.getElementById('showIssueArticles')?.addEventListener('click', () => {
    issueExpanded = !issueExpanded;
    renderIssueRows({displayOnly:true});
    if (!issueExpanded) document.getElementById('currentIssueHeading')?.scrollIntoView({block:'start'});
  });
  document.getElementById('currentIssueThemes')?.addEventListener('click', event => {
    if (!event.target.closest('[data-issue-reset]')) return;
    issueType = issueArticles.some(article => article.articleType === 'Research Article') ? 'Research Article' : '';
    issueExpanded = false;
    const topic = document.getElementById('issueTopicFilter');
    if (topic) topic.value = '';
    renderIssueRows();
  });

  async function renderFeaturedBriefing() {
    const root = document.getElementById('featuredBriefing');
    if (!root) return;
    const candidates = [...issueArticles, ...articleIndex.filter(article => !issueArticles.includes(article))].filter(article => podcastFor(article)).slice(0, 5);
    for (const article of candidates) {
      const podcast = podcastFor(article);
      try {
        // Media elements can play cross-origin release assets without CORS.
        // A fetch(HEAD) cannot: github.com's redirect intentionally lacks CORS.
        if (podcast.audio.startsWith('https://')) {
          await new Promise((resolve,reject) => {
            const probe = new Audio();
            const timer = setTimeout(() => done(false), 10000);
            const done = ok => {
              clearTimeout(timer);probe.onloadedmetadata = probe.onerror = null;
              probe.removeAttribute('src');probe.load();
              ok ? resolve() : reject(new Error('Audio unavailable'));
            };
            probe.preload = 'metadata';probe.onloadedmetadata = () => done(true);probe.onerror = () => done(false);probe.src = podcast.audio;
          });
        } else {
          const response = await fetch(podcast.audio, {method:'HEAD'});
          if (!response.ok) continue;
        }
        const bars = [4,8,6,12,19,31,40,28,44,33,25,18,27,15,10,6,8,11,17,29,38,26,19,11,15,18,13,8,6,5,9,15,20,34,28,18,24,13,9,5,11,20,13,7,4];
        const waveform = `<svg viewBox="0 0 350 50" fill="none" aria-hidden="true">${bars.map((height,index) => `<path d="M${index * 7.7 + 2} ${25-height/2}v${height}" stroke="currentColor" stroke-width="2.7" stroke-linecap="round" opacity="${index < 22 ? 1 : .34}"/>`).join('')}</svg>`;
        root.innerHTML = `<div class="briefing-wave"><button class="briefing-play" id="featuredPlay" type="button" aria-label="Play briefing: ${escapeHTML(article.title)}" aria-pressed="false" aria-controls="featuredAudio">${playIcon}</button>${waveform}</div>
          <a class="featured-episode" href="${articleURL(article)}" title="${escapeHTML(article.title)}">${escapeHTML(article.title)}</a>
          <p class="featured-duration">${escapeHTML(podcast.duration || '')} · Article briefing</p>
          <audio class="featured-audio" id="featuredAudio" controls preload="none" data-audio-title="${escapeHTML(article.title)}" src="${escapeHTML(podcast.audio)}" hidden></audio>`;
        const audio = document.getElementById('featuredAudio');
        const button = document.getElementById('featuredPlay');
        const setPlaying = playing => {
          button.setAttribute('aria-pressed', String(playing));
          button.setAttribute('aria-label', `${playing ? 'Pause' : 'Play'} briefing: ${article.title}`);
          button.innerHTML = playing ? pauseIcon : playIcon;
        };
        button.addEventListener('click', () => {
          audio.hidden = false;
          if (audio.paused) audio.play().catch(() => { setPlaying(false); });
          else audio.pause();
        });
        audio.addEventListener('play', () => setPlaying(true));
        audio.addEventListener('pause', () => setPlaying(false));
        audio.addEventListener('ended', () => setPlaying(false));
        audio.addEventListener('error', () => {
          button.disabled = true;
          button.setAttribute('aria-label','Audio temporarily unavailable');
          audio.hidden = true;
          root.querySelector('.featured-duration').textContent = 'Audio temporarily unavailable. Read the source article above.';
        });
        return;
      } catch { /* Try another real episode before displaying a fallback. */ }
    }
    root.innerHTML = '<p class="source-note">No audio episode is available right now. Browse the article library below.</p>';
  }

  function renderLibrary({ append = false, restore = false } = {}) {
    const grid = document.getElementById('libraryGrid');
    const count = document.getElementById('libraryCount');
    const search = normalized(document.getElementById('librarySearch')?.value || '').trim().replace(/^https?:\/\/(?:dx\.)?doi\.org\//, '');
    const topic = document.getElementById('topicFilter')?.value || '';
    const volume = document.getElementById('volumeFilter')?.value || '';
    const year = document.getElementById('yearFilter')?.value || '';
    const media = document.getElementById('mediaFilter')?.value || '';
    const sort = document.getElementById('sortOrder')?.value || 'newest';
    if (!grid) return;
    if (!append && !restore) visibleCount = 18;
    if (browsing && window.history?.replaceState) {
      const path = browsing.libraryPath(libraryValues(), visibleCount).split('#')[0];
      window.history.replaceState(null, '', path + (window.location.hash || ''));
    }
    const searching = Boolean(search || topic || volume || year || media);
    grid.hidden = !searching;
    const paging = document.getElementById('libraryPaging');
    if (paging) paging.hidden = !searching;
    if (!searching) {
      grid.innerHTML = '';
      renderedCount = 0;
      if (count) count.textContent = `${articleIndex.length} ${articleIndex.length === 1 ? 'article' : 'articles'}`;
      const range = document.getElementById('libraryRange');
      if (range) range.textContent = '';
      const more = document.getElementById('loadMoreArticles');
      if (more) more.hidden = true;
      return;
    }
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
          <a class="library-link" href="${articleURL(article, 'library')}">Open full text on AJPC →</a>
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

  function setPodcastPlaying(audio, playing) {
    const panel = audio.closest?.('.podcast-player');
    if (!panel) return;
    const status = panel.querySelector('.podcast-playback-status');
    if (playing && status) status.hidden = true;
    document.querySelectorAll('[data-podcast-target]').forEach(button => {
      if (button.dataset.podcastTarget === panel.id) button.classList.toggle('playing', playing);
    });
  }

  function podcastPlaybackError(audio) {
    setPodcastPlaying(audio, false);
    const status = audio.closest?.('.podcast-player')?.querySelector('.podcast-playback-status');
    if (status) {
      status.textContent = 'Could not start this briefing. Try the audio controls or download the MP3.';
      status.hidden = false;
    }
  }

  document.addEventListener('click', event => {
    const podcastToggle = event.target.closest('[data-podcast-target]');
    if (podcastToggle) {
      const player = document.getElementById(podcastToggle.dataset.podcastTarget || '');
      if (!player) return;
      const audio = player.querySelector('audio');
      if (!audio) return;
      const title = podcastToggle.dataset.podcastTitle || 'this article';
      if (!player.hidden) {
        audio.pause();
        player.hidden = true;
        podcastToggle.setAttribute('aria-expanded', 'false');
        podcastToggle.setAttribute('aria-label', `Listen to the briefing for ${title}`);
        podcastToggle.setAttribute('title', `Listen to the briefing for ${title}`);
        setPodcastPlaying(audio, false);
        return;
      }
      player.hidden = false;
      podcastToggle.setAttribute('aria-expanded', 'true');
      podcastToggle.setAttribute('aria-label', `Stop briefing and close player for ${title}`);
      podcastToggle.setAttribute('title', `Stop briefing and close player for ${title}`);
      const status = player.querySelector('.podcast-playback-status');
      if (status) status.hidden = true;
      // Keep play inside the click gesture so mobile browsers can start immediately.
      // Reopening a collapsed player resumes from its saved position.
      try {
        audio.play()?.catch(error => {
          if (error?.name !== 'AbortError' && audio.paused) podcastPlaybackError(audio);
        });
      } catch {
        podcastPlaybackError(audio);
      }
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
    setPodcastPlaying(event.target, true);
  }, true);
  for (const type of ['pause', 'ended']) {
    document.addEventListener(type, event => setPodcastPlaying(event.target, false), true);
  }
  document.addEventListener('error', event => {
    if (event.target.closest?.('.podcast-player')) podcastPlaybackError(event.target);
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

  function rememberLibraryPosition(event) {
    const link = event.target.closest?.('a');
    if (!link?.closest?.('.library-card') || !/^article-PMC\d+\.html\?/.test(link.getAttribute('href') || '')) return;
    try { browsing?.remember(window.sessionStorage, libraryReturnPath(), window.scrollY); } catch { /* Storage can be disabled. */ }
  }
  document.addEventListener('pointerdown', rememberLibraryPosition);
  document.addEventListener('click', rememberLibraryPosition);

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
  function browseAudio(event) {
    event?.preventDefault();
    resetFilters();
    document.getElementById('mediaFilter').value = 'audio';
    openLibrary();
    renderLibrary();
    document.getElementById('library')?.scrollIntoView({ behavior: window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches ? 'auto' : 'smooth' });
  }
  document.getElementById('browseAudio')?.addEventListener('click', browseAudio);
  document.querySelectorAll('[data-browse-audio]').forEach(link => link.addEventListener('click', browseAudio));
  function openLibrary() {
    if (window.location.hash !== '#library') window.location.hash = '#library';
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
    document.getElementById('library')?.scrollIntoView({ behavior: window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches ? 'auto' : 'smooth' });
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
      const query = typeof URLSearchParams !== 'undefined' ? new URLSearchParams(window.location.search || '') : null;
      if (query?.has('q')) {
        const value = query.get('q');
        document.getElementById('librarySearch').value = value;
        document.getElementById('globalSearchInput').value = value;
        openLibrary();
      }
      if (query?.has('topic')) {
        document.getElementById('topicFilter').value = query.get('topic');
        openLibrary();
      }
      if (query?.has('volume')) {
        document.getElementById('volumeFilter').value = query.get('volume');
        openLibrary();
      }
      if (query?.get('format') === 'audio') {
        document.getElementById('mediaFilter').value = 'audio';
        openLibrary();
      }
      if (query?.has('year')) document.getElementById('yearFilter').value = query.get('year');
      if (['newest','oldest','title'].includes(query?.get('sort'))) document.getElementById('sortOrder').value = query.get('sort');
      visibleCount = browsing?.resultLimit(query?.get('limit') || 18) || 18;
      renderLibrary({restore:true});
      const returning = query?.get('resume') === '1' || window.performance?.getEntriesByType('navigation')?.[0]?.type === 'back_forward';
      if (returning && browsing) {
        let y = null;
        try { y = browsing.position(window.sessionStorage, libraryReturnPath()); } catch { /* Storage can be disabled. */ }
        if (y !== null) {
          Promise.resolve(document.fonts?.ready).then(() => window.requestAnimationFrame(() => window.requestAnimationFrame(() => {
            const previous = document.documentElement.style.scrollBehavior;
            document.documentElement.style.scrollBehavior = 'auto';
            window.scrollTo(0, y);
            document.documentElement.style.scrollBehavior = previous;
          })));
        }
      }
      const status = document.getElementById('libraryStatus');
      if (status) {
        status.textContent = '';
        status.hidden = true;
      }
    })
    .catch(error => {
      console.error(error);
      const featured = document.getElementById('featuredArticle');
      const issue = document.getElementById('currentIssueThemes');
      const grid = document.getElementById('libraryGrid');
      if (featured) featured.innerHTML = '<div class="error-reader">The article library is temporarily unavailable. Please try again shortly.</div>';
      if (issue) issue.innerHTML = '<p class="feed-status">Article feed unavailable.</p>';
      if (grid) {
        grid.hidden = false;
        grid.innerHTML = '<div class="empty-state">Please try again shortly or <a href="https://www.sciencedirect.com/journal/american-journal-of-preventive-cardiology/issues">browse AJPC on the publisher’s website</a>.</div>';
      }
      const status = document.getElementById('libraryStatus');
      const count = document.getElementById('libraryCount');
      if (status) { status.hidden = false; status.textContent = 'The article library is temporarily unavailable.'; }
      if (count) count.textContent = 'Unavailable';
    });
})();
