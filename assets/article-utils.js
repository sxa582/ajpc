(function (target) {
  'use strict';
  const clean = value => String(value || '').replace(/[\r\n]+/g, ' ').trim();
  function safeURL(value, base, mailto = false) {
    try {
      const url = new URL(value, base);
      return (['http:', 'https:'].includes(url.protocol) || (mailto && url.protocol === 'mailto:')) ? url.href : null;
    } catch { return null; }
  }
  function citationRIS(article) {
    const fields = [['TY', 'JOUR'], ['TI', article.title], ['JO', article.journal], ['PY', article.year || article.published?.slice(0, 4)], ['DA', article.published], ['VL', article.volume], ['IS', article.issue], ['SP', article.articleNumber], ['DO', article.doi], ['UR', article.pmcUrl]];
    (article.authors || []).forEach(author => fields.push(['AU', author.surname ? [author.surname, author.given].filter(Boolean).join(', ') : author.display]));
    return fields.filter(([, value]) => value).map(([key, value]) => `${key}  - ${clean(value)}`).join('\r\n') + '\r\nER  - \r\n';
  }
  function sanitizeHTML(value, { tables = false } = {}, dom = document) {
    const tags = new Set(['A', 'B', 'STRONG', 'I', 'EM', 'SUB', 'SUP', 'SPAN', 'BR']);
    if (tables) ['TABLE', 'THEAD', 'TBODY', 'TFOOT', 'TR', 'TD', 'TH', 'CAPTION'].forEach(tag => tags.add(tag));
    const blocked = new Set(['SCRIPT', 'STYLE', 'IFRAME', 'OBJECT', 'EMBED', 'SVG', 'FORM', 'INPUT', 'BUTTON', 'IMG']);
    const template = dom.createElement('template');
    template.innerHTML = String(value || '');
    function walk(parent) {
      [...parent.childNodes].forEach(child => {
        if (child.nodeType !== 1) return;
        if (blocked.has(child.tagName)) { child.remove(); return; }
        walk(child);
        if (!tags.has(child.tagName)) { child.replaceWith(...child.childNodes); return; }
        [...child.attributes].forEach(attribute => {
          if (child.tagName === 'A' && attribute.name === 'href') {
            const href = safeURL(attribute.value, dom.baseURI, true);
            if (href) child.setAttribute('href', href); else child.removeAttribute('href');
          } else if (['TD', 'TH'].includes(child.tagName) && ['colspan', 'rowspan'].includes(attribute.name) && /^\d{1,2}$/.test(attribute.value)) {
            // Keep bounded table layout attributes.
          } else if (child.tagName === 'SPAN' && attribute.name === 'class' && /^(underline|monospace)$/.test(attribute.value)) {
            // Only importer-generated presentation classes are supported.
          } else child.removeAttribute(attribute.name);
        });
        if (child.tagName === 'A' && child.hasAttribute('href')) {
          child.setAttribute('target', '_blank');
          child.setAttribute('rel', 'noopener noreferrer');
        }
      });
    }
    walk(template.content);
    return template.innerHTML;
  }
  target.safeURL = safeURL;
  target.citationRIS = citationRIS;
  target.licenseMessage = article => {
    const license = article.license || '';
    if (/^CC BY-NC-ND (3|4)\.0$/.test(license)) return 'Noncommercial redistribution with attribution is permitted. Sharing adaptations is not permitted under this license.';
    if (/^CC BY-NC (3|4)\.0$/.test(license)) return 'Sharing and adaptation with attribution are permitted for noncommercial purposes.';
    if (/^CC BY (3|4)\.0$/.test(license)) return 'Sharing and adaptation with attribution are permitted.';
    return 'See the original source license for reuse conditions.';
  };
  target.allowsAutomatedBriefing = (article, briefing) => /^CC BY (3|4)\.0$/.test(article.license || '') || Boolean(briefing?.aiGenerated && briefing.permissionBasis === 'owner-instruction' && article.contentHash && briefing.sourceHash === article.contentHash);
  target.audioURL = value => {
    if (typeof value !== 'string') return null;
    if (/^assets\/podcasts\/PMC\d+[-A-Za-z0-9_.]*\.mp3$/.test(value)) return value;
    try {
      const url = new URL(value);
      return url.protocol === 'https:' && url.hostname === 'github.com' && !url.username && !url.password && !url.search && !url.hash
        && /^\/sxa582\/ajpc\/releases\/download\/ajpc-briefings\/PMC\d+[-A-Za-z0-9_.]*\.mp3$/.test(url.pathname) ? url.href : null;
    } catch { return null; }
  };
  target.allowsRecording = (article, recording) => Boolean(recording && recording.available !== false && target.audioURL(recording.audio)
    && (!recording.sourceHash || recording.sourceHash === article.contentHash)
    && (target.allowsAutomatedBriefing(article, recording) || (recording.ownerProvided && recording.permissionBasis === 'owner-instruction'
      && article.contentHash && recording.sourceHash === article.contentHash)));
  target.sanitizeHTML = sanitizeHTML;
  target.articlePath = pmcid => /^PMC\d+$/.test(String(pmcid || '').toUpperCase()) ? `article-${String(pmcid).toUpperCase()}.html` : null;
  target.pdfURL = article => {
    const version = article.pmcidVersion || '';
    return /^PMC\d+\.\d+$/.test(version) ? `https://pmc-oa-opendata.s3.amazonaws.com/${version}/${version}.pdf` : null;
  };
  target.videoURL = value => {
    if (typeof value !== 'string') return null;
    try {
      const url = new URL(value);
      return url.protocol === 'https:' && url.host === 'github.com' && !url.username && !url.password && !url.search && !url.hash
        && /^\/sxa582\/ajpc\/releases\/download\/ajpc-explainers\/PMC\d+[-A-Za-z0-9_.]*\.mp4$/.test(url.pathname) ? url.href : null;
    } catch { return null; }
  };
  target.allowsVideo = (article,video) => Boolean(article && video && video.available !== false && target.videoURL(video.video)
    && article.contentHash && video.sourceHash === article.contentHash);
})(typeof module === 'object' && module.exports ? module.exports : (window.AJPCArticleUtils = {}));
