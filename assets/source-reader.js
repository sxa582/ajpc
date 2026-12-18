(function (target) {
  'use strict';

  // Adopt the complete preserved article into the reader without its document
  // styles, active content, or IDs that could collide with the surrounding page.
  function prepareSourceDocument(value, sourcePath, dom = document) {
    const sourceURL = new URL(sourcePath, dom.baseURI);
    const pmcid = sourceURL.pathname.match(/\/data\/fulltext\/(PMC\d+)\.html$/)?.[1];
    if (!pmcid || sourceURL.origin !== new URL(dom.baseURI).origin) throw new Error('Invalid article source path');
    const template = dom.createElement('template');
    template.innerHTML = String(value);
    const front = template.content.querySelector('#article-front');
    const body = template.content.querySelector('#article-body');
    const back = template.content.querySelector('#article-back');
    const footer = template.content.querySelector('#article-footer');
    if (!body) throw new Error('The complete article body is unavailable');

    // Hide PMC delivery flags and stylesheet boilerplate only in the native
    // reader. The archived original HTML and JATS XML remain unchanged.
    if (footer) {
      for (const area of footer.querySelectorAll('.metadata-area')) {
        const heading = [...area.children].find(node => node.matches('.metadata-entry') && /^Custom metadata:\s*$/i.test(node.textContent.trim()));
        if (!heading) continue;
        let removed = false;
        for (const entry of area.querySelectorAll('.metadata-chunk > .metadata-entry')) {
          const key = entry.querySelector('.generated > .data')?.textContent.trim() || '';
          if (/^pmc-(?:(?:status|prop)-[a-z0-9-]+|license-ref)$/i.test(key)) {
            entry.remove();
            removed = true;
          }
        }
        if (removed && [...area.children].every(node => node === heading || (node.matches('.metadata-chunk') && !node.children.length && !node.textContent.trim()))) area.remove();
      }
      for (const branding of footer.querySelectorAll('.branding')) {
        if (!/^This display is generated from NISO JATS XML with jats-html\.xsl\. The XSLT engine is libxslt\.$/.test(branding.textContent.trim().replace(/\s+/g, ' '))) continue;
        const rule = branding.previousElementSibling;
        if (rule?.matches('hr.part-rule')) rule.remove();
        branding.remove();
      }
    }
    const panels = front ? [...front.children].filter(node => node.querySelector('.callout-title')) : [];
    const ids = new Map();
    let counter = 0;
    const prefix = `jats-${pmcid}-`;
    const allowed = new Set('A B STRONG I EM SUB SUP SPAN BR DIV P H1 H2 H3 H4 H5 H6 UL OL LI DL DT DD BLOCKQUOTE PRE CODE HR FIGURE FIGCAPTION IMG TABLE THEAD TBODY TFOOT TR TD TH CAPTION COLGROUP COL DETAILS SUMMARY MATH MI MO MROW MSPACE MN MTEXT MSUB MFRAC MSUP MSTYLE MSQRT MTD MSUBSUP MUNDEROVER MOVER MTR MUNDER MTABLE'.split(' '));
    const blocked = new Set('SCRIPT STYLE IFRAME OBJECT EMBED SVG FORM INPUT BUTTON TEXTAREA SELECT TEMPLATE BASE LINK META TITLE ANNOTATION-XML'.split(' '));
    const mathAttributes = new Set('display mathvariant mathsize mathcolor mathbackground stretchy symmetric largeop movablelimits accent accentunder fence separator form lspace rspace linethickness bevelled notation columnalign rowalign columnspacing rowspacing scriptlevel displaystyle width height depth'.split(' '));

    function imageURL(value) {
      if (/^data:image\/svg\+xml;base64,[A-Za-z0-9+/]+=*$/.test(value) && value.length < 140000) return value;
      try {
        const url = new URL(value, sourceURL);
        if (url.protocol === 'https:' && url.hostname === 'pmc-oa-opendata.s3.amazonaws.com') return url.href;
        if (url.origin === sourceURL.origin && new RegExp(`/assets/pmc/${pmcid}/[A-Za-z0-9._-]+$`).test(url.pathname)) return url.href;
      } catch {}
      return null;
    }

    function clean(parent) {
      [...parent.childNodes].forEach(node => {
        if (node.nodeType === 8) { node.remove(); return; }
        if (node.nodeType !== 1) return;
        const tag = node.localName.toUpperCase();
        if (blocked.has(tag)) { node.remove(); return; }
        clean(node);
        if (!allowed.has(tag)) { node.replaceWith(...node.childNodes); return; }
        const originalID = node.getAttribute('id');
        const classes = (node.getAttribute('class') || '').split(/\s+/).filter(token => /^[a-zA-Z][a-zA-Z0-9_-]*$/.test(token));
        const href = node.getAttribute('href');
        const src = node.getAttribute('src');
        [...node.attributes].forEach(attribute => {
          const name = attribute.name.toLowerCase();
          const numeric = ['TD', 'TH', 'COL', 'COLGROUP'].includes(tag) && ['colspan', 'rowspan', 'span'].includes(name) && /^[1-9]\d{0,2}$/.test(attribute.value);
          const descriptive = ['alt', 'title', 'aria-label', 'lang'].includes(name);
          const math = node.namespaceURI === 'http://www.w3.org/1998/Math/MathML' && mathAttributes.has(name);
          if (!numeric && !descriptive && !math) node.removeAttribute(attribute.name);
        });
        if (originalID) {
          node.id = `${prefix}id-${counter++}`;
          if (!ids.has(originalID)) ids.set(originalID, node.id);
        }
        if (classes.length) node.setAttribute('class', classes.map(token => `source-${token}`).join(' '));
        if (tag === 'A' && href) node.setAttribute('data-source-href', href);
        if (tag === 'IMG') {
          const safe = imageURL(src || '');
          if (!safe) throw new Error('An article image has an unverified source');
          node.setAttribute('src', safe);
          node.setAttribute('loading', safe.startsWith('data:') ? 'eager' : 'lazy');
          node.setAttribute('decoding', 'async');
        }
        if (tag === 'H1') {
          const heading = dom.createElement('h2');
          [...node.attributes].forEach(attribute => heading.setAttribute(attribute.name, attribute.value));
          heading.append(...node.childNodes);
          node.replaceWith(heading);
        }
      });
    }
    clean(template.content);
    for (const anchor of template.content.querySelectorAll('a[data-source-href]')) {
      const href = anchor.getAttribute('data-source-href');
      anchor.removeAttribute('data-source-href');
      if (href.startsWith('#')) {
        let id = href.slice(1);
        try { id = decodeURIComponent(id); } catch {}
        if (ids.has(id)) { anchor.setAttribute('href', `#${ids.get(id)}`); continue; }
      }
      try {
        const url = new URL(href, sourceURL);
        if (['http:', 'https:', 'mailto:'].includes(url.protocol)) {
          anchor.setAttribute('href', url.href);
          anchor.setAttribute('target', '_blank');
          anchor.setAttribute('rel', 'noopener noreferrer');
        }
      } catch {}
    }

    const container = dom.createElement('div');
    container.className = 'native-source';
    const toc = [];
    function sectionHeading(heading, level = 1) {
      if (!heading.id) heading.id = `${prefix}heading-${counter++}`;
      toc.push({title: heading.textContent.trim(), id: heading.id, level});
    }
    for (const panel of panels) {
      panel.classList.add('abstract-box', 'article-section');
      const old = panel.querySelector('.source-callout-title');
      const heading = dom.createElement('h2');
      heading.id = old.id || `${prefix}heading-${counter++}`;
      heading.append(...old.childNodes);
      old.replaceWith(heading);
      sectionHeading(heading);
      container.append(panel);
    }
    body.classList.add('source-main');
    if (back) back.classList.add('source-main');
    container.append(body);
    if (back) container.append(back);
    const headings = [...container.querySelectorAll('.source-main h2, .source-main h3')].filter(heading => !heading.closest('.source-fig, .source-table-wrap, .source-ref-list .source-ref-list, .source-footnote'));
    headings.forEach(heading => sectionHeading(heading, heading.tagName === 'H2' ? 1 : 2));
    container.querySelectorAll('.source-section').forEach(section => {
      const heading = [...section.children].find(node => /^H[234]$/.test(node.tagName));
      const label = [...section.children].find(node => node.tagName === 'H5' && node.classList.contains('source-label'));
      if (!heading || !label) return;
      const number = dom.createElement('span');
      number.className = 'source-section-number';
      if (label.id) number.id = label.id;
      number.append(...label.childNodes);
      heading.prepend(number, dom.createTextNode(' '));
      label.remove();
    });
    if (!headings.length) toc.push({title:'Full article', id:body.id, level:1});
    container.querySelectorAll('.source-section, .source-back-section').forEach(section => section.classList.add('article-section'));
    container.querySelectorAll('table').forEach(table => {
      const wrapper = dom.createElement('div');
      wrapper.className = 'article-table-wrap';
      wrapper.setAttribute('tabindex', '0');
      wrapper.setAttribute('role', 'region');
      wrapper.setAttribute('aria-label', 'Article table');
      table.replaceWith(wrapper);
      wrapper.append(table);
    });
    const details = dom.createElement('details');
    details.className = 'source-publication-details article-section';
    details.id = `${prefix}publication-details`;
    const summary = dom.createElement('summary');
    summary.textContent = 'Publication details and original notices';
    details.append(summary);
    if (front) details.append(front);
    if (footer) details.append(footer);
    container.append(details);
    toc.push({title:'Publication details', id:details.id, level:1});
    return {html:container.outerHTML, toc};
  }

  target.prepareSourceDocument = prepareSourceDocument;
})(typeof module === 'object' && module.exports ? module.exports : (window.AJPCSourceReader = {}));
