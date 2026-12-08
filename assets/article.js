(() => {
  'use strict';

  const root = document.getElementById('readerRoot');
  const params = new URLSearchParams(window.location.search);
  const pmcid = (document.body.dataset.pmcid || params.get('pmcid') || '').toUpperCase();
  const returnPath = window.AJPCBrowseState?.safeReturnPath(params.get('return'));
  if (returnPath) {
    const destination = new URL(returnPath, window.location.href);
    destination.searchParams.set('resume', '1');
    const back = document.querySelector('.home-link');
    if (back) {
      back.href = `index.html${destination.search}#library`;
      back.textContent = '← Back to results';
    }
  }

  function escapeHTML(value) {
    return String(value ?? '').replace(/[&<>'"]/g, character => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;'
    })[character]);
  }

  const { sanitizeHTML, citationRIS, licenseMessage, allowsAutomatedBriefing } = window.AJPCArticleUtils;

  const slugify = (value, index) => {
    const slug = String(value || `section-${index + 1}`).toLowerCase()
      .normalize('NFKD').replace(/[\u0300-\u036f]/g, '')
      .replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
    return `${slug || 'section'}-${index + 1}`;
  };

  function blockHTML(block) {
    if (!block || !block.type) return '';
    if (block.type === 'paragraph') return `<p>${sanitizeHTML(block.html || escapeHTML(block.text || ''))}</p>`;
    if (block.type === 'heading') return `<h3>${escapeHTML(block.text || '')}</h3>`;
    if (block.type === 'list') {
      const tag = block.ordered ? 'ol' : 'ul';
      return `<${tag}>${(block.items || []).map(item => `<li>${sanitizeHTML(item)}</li>`).join('')}</${tag}>`;
    }
    if (block.type === 'quote') return `<blockquote class="article-quote">${sanitizeHTML(block.html || block.text || '')}</blockquote>`;
    if (block.type === 'figure') {
      const image = block.src ? `<img src="${escapeHTML(block.src)}" alt="${escapeHTML(block.alt || block.label || 'Article figure')}" loading="lazy" decoding="async" />` : '';
      return `<figure class="article-figure">${image}<figcaption>${block.label ? `<strong>${escapeHTML(block.label)}.</strong> ` : ''}${sanitizeHTML(block.caption || '')}</figcaption></figure>`;
    }
    if (block.type === 'table') return `<div class="article-table-wrap" tabindex="0" role="region" aria-label="${escapeHTML(block.label || 'Article table')}">${block.label ? `<div style="padding:12px;font-weight:800">${escapeHTML(block.label)}</div>` : ''}${sanitizeHTML(block.html || '', { tables: true })}${block.caption ? `<div style="padding:12px;color:var(--muted);font-size:.74rem">${sanitizeHTML(block.caption)}</div>` : ''}</div>`;
    return '';
  }

  function sectionHTML(section, index) {
    const id = slugify(section.title, index);
    const heading = Math.max(2, Math.min(4, Number(section.level || 1) + 1));
    return `<section class="article-section" id="${id}">
      <h${heading}>${escapeHTML(section.title || `Section ${index + 1}`)}</h${heading}>
      ${(section.blocks || []).map(blockHTML).join('')}
    </section>`;
  }

  function citationText(article) {
    const authors = (article.authors || []).map(author => author.display || [author.given, author.surname].filter(Boolean).join(' ')).filter(Boolean).join(', ');
    const journalBits = [article.journal, article.year || String(article.published || '').slice(0, 4), article.volume ? `${article.volume}:${article.articleNumber || ''}` : article.articleNumber].filter(Boolean).join('. ');
    return `${authors}. ${article.title}. ${journalBits}. doi:${article.doi || ''}`.replace(/\s+/g, ' ').trim();
  }

  function render(article, podcast, briefings, sourceView, video) {
    if (!window.AJPCArticleUtils.allowsRecording(article, podcast)) podcast = null;
    if (podcast?.sourceHash && podcast.sourceHash !== article.contentHash) podcast = null;
    const candidate = briefings?.[article.pmcid];
    const briefing = allowsAutomatedBriefing(article, candidate) && article.contentHash && candidate?.sourceHash === article.contentHash ? candidate : null;
    document.title = `${article.title} | AJPC`;
    const sections = Array.isArray(article.sections) ? article.sections : [];
    const sourceDocument = article.fullTextFormat === 'source-html' && /^data\/fulltext\/PMC\d+\.html$/.test(article.sourceHtml || '') ? article.sourceHtml : null;
    const toc = [
      ...(!sourceDocument && article.abstract?.length ? [{ title: 'Abstract', id: 'abstract' }] : []),
      ...(sourceView ? sourceView.toc : []),
      ...sections.map((section, index) => ({ title: section.title || `Section ${index + 1}`, id: slugify(section.title, index), level: section.level || 1 })),
      ...(article.references?.length ? [{ title: 'References', id: 'references' }] : [])
    ];
    const abstract = (sourceDocument ? [] : (article.abstract || [])).map(item => `<p>${sanitizeHTML(item.html || item.text || item)}</p>`).join('');
    const references = (article.references || []).length ? `<section class="article-section" id="references"><h2>References</h2><ol class="reference-list">${article.references.map(ref => `<li>${sanitizeHTML(ref.html || ref.text || ref)}</li>`).join('')}</ol></section>` : '';
    const notice = article.notice ? `<div class="article-license" style="border-left-color:var(--accent);background:#fff1f4;color:#6f2232"><strong>Prototype note:</strong> ${escapeHTML(article.notice)}</div>` : '';
    const licenseURL = article.licenseUrl || 'https://creativecommons.org/licenses/by/4.0/';
    const authors = (article.authors || []).map(author => escapeHTML(author.display || [author.given, author.surname].filter(Boolean).join(' '))).join(', ');
    const podcastCard = podcast ? `<div class="article-podcast-card">
      <div class="article-podcast-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M5 12a7 7 0 0 1 14 0v5a2 2 0 0 1-2 2h-2v-6h3v-1a6 6 0 0 0-12 0v1h3v6H7a2 2 0 0 1-2-2v-5Z"/></svg></div>
      <div class="article-podcast-copy"><strong>${escapeHTML(podcast.title || 'AJPC Briefing')}</strong><span>${escapeHTML(podcast.description || 'Listen to a concise audio briefing for this article.')} ${escapeHTML(podcast.duration || '')}</span></div>
      <audio controls preload="metadata" data-audio-title="${escapeHTML(article.title)}" src="${escapeHTML(podcast.audio)}">Your browser does not support audio playback.</audio>
      <a href="${escapeHTML(podcast.audio)}" download>Download MP3</a>
      <p class="source-note">Read the source article for full context.</p>
    </div>` : '';

    root.innerHTML = `
      <section class="article-hero">
        <div class="container">
          <div class="article-type">${escapeHTML(article.articleType || 'Open-access article')}</div>
          <h1>${escapeHTML(article.title)}</h1>
          <div class="article-authors">${authors}</div>
          <div class="article-citation-row">
            <span>${escapeHTML(article.journal || 'American Journal of Preventive Cardiology')}</span>
            <span>${article.published ? `Published ${escapeHTML(article.published)}` : ''}</span>
            <span>${article.volume ? `Volume ${escapeHTML(article.volume)}` : ''}${article.articleNumber ? ` · ${escapeHTML(article.articleNumber)}` : ''}</span>
            <span>${escapeHTML(article.pmcid || '')}</span>
          </div>
          <div class="article-license"><strong>${escapeHTML(article.license || 'Source license')}.</strong> © ${escapeHTML(article.copyright || 'The Authors')}. ${escapeHTML(licenseMessage(article))} <a href="${escapeHTML(licenseURL)}" target="_blank" rel="noopener noreferrer"><u>View license</u></a>. ${sourceDocument ? 'Full text is formatted for this reader; the unchanged source XML is available under Original source.' : 'The article has been reformatted for display; source content is retained.'}
          ${article.permissionNotices || article.licenseText ? `<details><summary>Original rights notices</summary><p>${escapeHTML(article.permissionNotices || article.licenseText)}</p></details>` : ''}</div>
          ${notice}
        </div>
      </section>
      <div class="container reader-shell">
        <nav class="reader-toc" aria-label="Article contents">
          <h2>In this article</h2>
          <ol>${toc.map(item => `<li data-level="${item.level || 1}"><a href="#${item.id}">${escapeHTML(item.title)}</a></li>`).join('')}</ol>
        </nav>
        <article class="article-body" id="articleBody">
          ${briefing ? `<aside class="abstract-box"><p>${escapeHTML(briefing.summary)}</p><p class="source-note">Read the full paper for complete findings, methods, and limitations.</p></aside>` : ''}
          ${abstract ? `<section class="abstract-box article-section" id="abstract"><h2>Abstract</h2>${abstract}</section>` : ''}
          ${sourceView ? sourceView.html : ''}
          ${sections.map(sectionHTML).join('')}
          ${references}
        </article>
        <aside class="reader-aside">
          <div class="aside-card"><h2>Article information</h2><p><strong>DOI</strong><br>${escapeHTML(article.doi || 'Not supplied')}</p><p><strong>PMCID</strong><br>${escapeHTML(article.pmcid || 'Not supplied')}</p><p><strong>License</strong><br>${escapeHTML(article.license || 'Open access')}</p></div>
          ${podcastCard}
          ${video ? `<div class="aside-card article-video-card"><h2>Video explainer</h2><a href="videos.html?pmcid=${encodeURIComponent(article.pmcid)}"><img src="${escapeHTML(video.poster)}" alt="${escapeHTML(video.title)}" loading="lazy" /><strong>${escapeHTML(video.title)}</strong></a><p>${escapeHTML(video.duration)} · A visual companion to this paper.</p><a class="text-link" href="videos.html?pmcid=${encodeURIComponent(article.pmcid)}">Watch explainer →</a></div>` : ''}
          <div class="aside-card"><h2>Keywords</h2><p>${(article.keywords || []).map(escapeHTML).join(' · ') || 'Not supplied'}</p></div>
          <div class="aside-card"><h2>Original source</h2><p>Source files and publication records for this article.</p><p><a id="pmcSource" class="text-link" href="${escapeHTML(article.pmcUrl || '#')}" target="_blank" rel="noopener noreferrer">View PMC record →</a></p>${sourceDocument ? `<p><a class="text-link" href="${escapeHTML(article.sourceXml)}" download>Download source XML</a></p>${article.originalPdfUrl ? `<p><a class="text-link" href="${escapeHTML(article.originalPdfUrl)}" target="_blank" rel="noopener noreferrer">Original PDF →</a></p>` : ''}<p><a class="text-link" href="${escapeHTML(sourceDocument)}" target="_blank" rel="noopener noreferrer">Standalone full text →</a></p>` : ''}</div>
        </aside>
      </div>`;

    function revealSourceTarget(hash, scroll = false) {
      if (!hash.startsWith('#jats-')) return;
      const target = document.getElementById(hash.slice(1));
      if (!target) return;
      let parent = target;
      while (parent && parent !== root) {
        if (parent.tagName === 'DETAILS') parent.open = true;
        parent = parent.parentElement;
      }
      if (scroll) target.scrollIntoView();
    }
    root.addEventListener('click', event => {
      const anchor = event.target.closest('a[href^="#jats-"]');
      if (anchor) revealSourceTarget(anchor.getAttribute('href'));
    });
    window.addEventListener('hashchange', () => revealSourceTarget(window.location.hash));
    revealSourceTarget(window.location.hash, true);
    if (sourceView) {
      let printDetails = null;
      window.addEventListener('beforeprint', () => {
        if (printDetails) return;
        printDetails = [...root.querySelectorAll('.native-source details:not([open])')];
        printDetails.forEach(details => { details.open = true; });
        root.querySelectorAll('.native-source img').forEach(image => { image.loading = 'eager'; });
      });
      window.addEventListener('afterprint', () => {
        printDetails?.forEach(details => { details.open = false; });
        printDetails = null;
      });
    }

    const doiURL = article.doi ? `https://doi.org/${article.doi}` : '#';
    document.getElementById('doiLink').href = doiURL;
    document.getElementById('doiLink').hidden = !article.doi;
    const pdf = window.AJPCArticleUtils.pdfURL(article);
    document.getElementById('pdfLink').hidden = !pdf;
    if (pdf) document.getElementById('pdfLink').href = pdf;
    ['copyCitation', 'downloadCitation', 'printArticle'].forEach(id => { document.getElementById(id).disabled = false; });
    document.getElementById('doiLinkFooter').href = doiURL;
    document.getElementById('pmcLinkFooter').href = article.pmcUrl || '#';
    document.getElementById('copyCitation').onclick = async () => {
      const text = citationText(article);
      try {
        await navigator.clipboard.writeText(text);
        document.getElementById('copyCitation').textContent = 'Copied';
        document.getElementById('readerStatus').textContent = 'Citation copied to clipboard.';
        setTimeout(() => { document.getElementById('copyCitation').textContent = 'Copy citation'; }, 1400);
      } catch {
        window.prompt('Copy this citation:', text);
      }
    };
    document.getElementById('printArticle').onclick = () => window.print();
    document.getElementById('downloadCitation').onclick = () => {
      const blob = new Blob([citationRIS(article)], { type: 'application/x-research-info-systems;charset=utf-8' });
      const href = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = href;
      link.download = `${article.pmcid}.ris`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(href), 1000);
      document.getElementById('readerStatus').textContent = 'Citation downloaded in RIS format.';
    };
    const metadata = { citation_title: article.title, citation_journal_title: article.journal,
      citation_publication_date: article.published, citation_doi: article.doi, citation_volume: article.volume,
      citation_issue: article.issue, citation_firstpage: article.articleNumber };
    Object.entries(metadata).forEach(([name, content]) => {
      if (!content) return;
      const meta = document.querySelector(`meta[name="${name}"]`) || document.createElement('meta');
      meta.name = name; meta.content = content; if (!meta.parentNode) document.head.appendChild(meta);
    });
    document.querySelectorAll('meta[name="citation_author"]').forEach(meta => meta.remove());
    (article.authors || []).forEach(author => {
      const meta = document.createElement('meta');
      meta.name = 'citation_author'; meta.content = author.display || [author.given, author.surname].filter(Boolean).join(' '); document.head.appendChild(meta);
    });
    const canonicalURL = new URL(window.AJPCArticleUtils.articlePath(article.pmcid), window.location.href);
    const canonical = document.querySelector('link[rel="canonical"]') || document.createElement('link');
    canonical.rel = 'canonical'; canonical.href = canonicalURL.href; if (!canonical.parentNode) document.head.appendChild(canonical);
    window.AJPCSharing?.update(document, article.title, canonicalURL.href);
    const ogTitle = document.querySelector('meta[property="og:title"]');
    if (ogTitle) ogTitle.content = document.title;
    const ogType = document.querySelector('meta[property="og:type"]');
    if (ogType) ogType.content = 'article';
    if (!document.body.dataset.pmcid && window.history?.replaceState) {
      const migrated = new URL(canonicalURL);
      if (returnPath) migrated.searchParams.set('return', returnPath);
      migrated.hash = window.location.hash;
      window.history.replaceState(null, '', migrated);
    }

    const links = [...document.querySelectorAll('.reader-toc a')];
    const observed = sourceView ? sourceView.toc.map(item => document.getElementById(item.id)).filter(Boolean) : [...document.querySelectorAll('.article-section')];
    if ('IntersectionObserver' in window) {
      const observer = new IntersectionObserver(entries => {
        const visible = entries.filter(entry => entry.isIntersecting).sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
        if (!visible) return;
        links.forEach(link => link.classList.toggle('active', link.getAttribute('href') === `#${visible.target.id}`));
      }, { rootMargin: '-15% 0px -70% 0px', threshold: [0, .2, .6] });
      observed.forEach(section => observer.observe(section));
    }
  }

  if (!/^PMC\d+$/.test(pmcid)) {
    root.innerHTML = '<div class="container loading-reader"><div class="error-reader">No valid PMCID was supplied. Return to the <a href="index.html"><u>AJPC article library</u></a>.</div></div>';
    return;
  }

  Promise.all([
    fetch(`data/articles/${encodeURIComponent(pmcid)}.json`, { cache: 'no-store' }).then(response => {
      if (!response.ok) throw new Error(`Article file returned ${response.status}`);
      return response.json();
    }),
    fetch('data/podcasts.json', { cache: 'no-store' }).then(response => response.ok ? response.json() : {}).catch(() => ({})),
    fetch('data/summaries.json', { cache: 'no-store' }).then(response => response.ok ? response.json() : {}).catch(() => ({})),
    fetch('data/videos.json', { cache: 'no-store' }).then(response => response.ok ? response.json() : {videos:[]}).catch(() => ({videos:[]}))
  ])
    .then(async ([article, podcasts, briefings, videos]) => {
      let sourceView = null;
      if (article.fullTextFormat === 'source-html') {
        if (!/^data\/fulltext\/PMC\d+\.html$/.test(article.sourceHtml || '')) throw new Error('Invalid article source path');
        const response = await fetch(article.sourceHtml);
        if (!response.ok) throw new Error(`Article source returned ${response.status}`);
        sourceView = window.AJPCSourceReader.prepareSourceDocument(await response.text(), article.sourceHtml);
      }
      const video = videos.videos?.find(v => v.pmcid === pmcid && window.AJPCArticleUtils.allowsVideo(article,v) && /^assets\/videos\/[A-Za-z0-9_-]+\.jpg$/.test(v.poster));
      render(article, podcasts[pmcid], briefings, sourceView, video);
    })
    .catch(error => {
      console.error(error);
      root.innerHTML = `<div class="container loading-reader"><div class="error-reader"><strong>This article is unavailable in the local reader.</strong><p>Search the <a href="index.html#library"><u>AJPC library</u></a> or <a href="https://pmc.ncbi.nlm.nih.gov/articles/${encodeURIComponent(pmcid)}/" target="_blank" rel="noopener noreferrer"><u>open its PMC record</u></a>.</p></div></div>`;
    });
})();
