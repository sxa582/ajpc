(async () => {
  'use strict';
  const {prepareSourceDocument} = window.AJPCSourceReader;
  const status = document.getElementById('status');
  const results = document.getElementById('results');
  const failures = [];
  let checked = 0;
  const assert = (value, message) => { if (!value) throw new Error(message); };
  const normalize = text => text.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
  const parse = text => { const node = document.createElement('template'); node.innerHTML = text; return node.content; };
  const fixture = '<div id="article-front"><h1>Original source title</h1><p>Original affiliation and copyright notice.</p><div class="metadata"><h4 class="callout-title">Abstract</h4><p>Original complete abstract.</p></div></div><div id="article-body"><div class="section"><a id="s1"></a><h2>Methods</h2><p id="readerRoot" class="reader-shell" onclick="alert(1)" style="position:fixed">Source findings <a href="#r1">1</a><a href="javascript:alert(1)">unsafe link</a>.</p><script>alert(1)</script><style>body{display:none}</style><iframe src="about:blank"></iframe><form><input></form><table><tr><td colspan="2">Original table cell</td></tr></table><p>Original table footnote</p><img src="../../assets/pmc/PMC1/fx1.gif" alt="Original inline graphic" onerror="alert(1)"><math display="block"><mfrac><mi>x</mi><mn>2</mn></mfrac></math></div></div><div id="article-back"><h2>References</h2><p id="r1">Original reference and credit.</p><a id="r1"></a><h2>Acknowledgments</h2><p>Original acknowledgments.</p></div><div id="article-footer"><p>Original license terms and notices.</p></div>';
  try {
    const view = prepareSourceDocument(fixture.replace('<h2>Methods</h2>', '<h2>Methods</h2><h5 class="label">1</h5>'), '../data/fulltext/PMC1.html');
    const native = parse(view.html);
    const adminRow = (key, value) => `<p class="metadata-entry"><span class="generated"><span class="data">${key}</span>: </span>${value}</p>`;
    const metadataArea = rows => `<div class="metadata-area"><p class="metadata-entry"><span class="generated">Custom metadata: </span></p><div class="metadata-chunk">${rows}</div></div>`;
    const technical = metadataArea(adminRow('pmc-status-qastatus', '0') + adminRow('pmc-prop-open-access', 'yes') + adminRow('pmc-license-ref', 'CC BY-NC-ND')) + metadataArea(adminRow('pmc-status-live', 'yes') + adminRow('author-record', 'Original author-provided metadata')) + '<hr class="part-rule"><div class="branding"><p>This display is generated from NISO JATS XML with <b>jats-html.xsl</b>. The XSLT engine is libxslt.</p></div>';
    const adminFixture = fixture.replace('Original license terms and notices.</p>', 'Original license terms and notices.</p>' + technical);
    const adminView = parse(prepareSourceDocument(adminFixture, '../data/fulltext/PMC1.html').html);
    for (const forbidden of ['pmc-status-qastatus', 'pmc-prop-open-access', 'pmc-license-ref', 'pmc-status-live', 'The XSLT engine is libxslt']) assert(!adminView.textContent.includes(forbidden), 'Technical metadata survived: ' + forbidden);
    assert(adminView.textContent.includes('Original author-provided metadata') && adminView.textContent.includes('Original license terms and notices.'), 'Author metadata or license text was lost');
    assert(adminView.querySelectorAll('.source-metadata-area').length === 1, 'Empty technical metadata area survived');
    assert(!adminView.querySelector('.source-branding, hr.source-part-rule'), 'Technical rendering footer survived');
    assert(!native.querySelector('script,style,iframe,form,input,h1'), 'Active content or duplicated title survived');
    assert(!native.querySelector('[onclick],[onerror],[style],#readerRoot,.reader-shell'), 'Source content can interfere with reader');
    assert(native.querySelector('a[href^="#jats-PMC1-"]'), 'Reference anchor was not connected');
    assert(!native.querySelector('a[href^="javascript:"]'), 'Unsafe link survived');
    assert(native.querySelector('img').src === new URL('../assets/pmc/PMC1/fx1.gif', location.href).href, 'Local original image resolved incorrectly');
    assert(native.querySelector('math').namespaceURI === 'http://www.w3.org/1998/Math/MathML', 'MathML namespace was lost');
    assert(native.querySelector('mfrac') && native.querySelector('td').colSpan === 2, 'Equations or table structure were lost');
    assert(native.querySelector('.source-section-number')?.textContent === '1' && view.toc.some(item => item.title === 'Methods'), 'Native section number or contents title changed');
    const editorial = prepareSourceDocument('<div id="article-body"><p>A complete editorial without an abstract or section headings.</p></div>', '../data/fulltext/PMC1.html');
    assert(editorial.toc.some(item => item.title === 'Full article') && editorial.html.includes('A complete editorial'), 'Unsectioned editorial is unavailable');
    const ids = [...native.querySelectorAll('[id]')].map(node => node.id);
    assert(ids.length === new Set(ids).size, 'Source IDs are duplicated');
    for (const text of ['Original complete abstract.', 'Original affiliation and copyright notice.', 'Original table footnote', 'Original reference and credit.', 'Original acknowledgments.', 'Original license terms and notices.']) assert(native.textContent.includes(text), 'Missing source text: ' + text);
    for (const item of view.toc) assert(native.querySelector(`[id="${item.id}"]`), 'Contents link has no target');
    for (const src of ['javascript:alert(1)', 'data:text/html,unsafe', 'https://untrusted.example/image.png', '../../assets/pmc/PMC2/fx1.gif']) {
      let rejected = false;
      try { prepareSourceDocument(fixture.replace('../../assets/pmc/PMC1/fx1.gif', src), '../data/fulltext/PMC1.html'); } catch { rejected = true; }
      assert(rejected, 'Unverified image source was allowed');
    }
    const glyph = 'data:image/svg+xml;base64,' + btoa('<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0L2 2"/></svg>');
    assert(parse(prepareSourceDocument(fixture.replace('../../assets/pmc/PMC1/fx1.gif', glyph), '../data/fulltext/PMC1.html').html).querySelector('img').src === glyph, 'Original inert SVG glyph was lost');
    results.textContent = 'PASS: source security, scoped IDs, reference links, original media, MathML, tables, notices, and contents navigation.\n';
    const index = await fetch('../data/articles.json').then(response => response.json());
    const articles = index.articles.filter(article => article.fullTextFormat === 'source-html');
    let cursor = 0;
    async function worker() {
      while (cursor < articles.length) {
        const article = articles[cursor++];
        try {
          const path = `../data/fulltext/${article.pmcid}.html`;
          const response = await fetch(path);
          assert(response.ok, 'Source file unavailable');
          const raw = await response.text();
          const before = parse(raw);
          const view = prepareSourceDocument(raw, path);
          const after = parse(view.html);
          const displayed = normalize(after.textContent);
          const walker = document.createTreeWalker(before, NodeFilter.SHOW_TEXT);
          while (walker.nextNode()) {
            const node = walker.currentNode;
            if (node.parentElement?.closest('head,style,script,title')) continue;
            // Omit only the technical metadata and generated XSLT credit from display checks.
            const branding = node.parentElement?.closest('#article-footer .branding');
            if (branding?.textContent.trim().replace(/\s+/g, ' ') === 'This display is generated from NISO JATS XML with jats-html.xsl. The XSLT engine is libxslt.') continue;
            const entry = node.parentElement?.closest('#article-footer .metadata-chunk > .metadata-entry');
            const area = entry?.closest('.metadata-area');
            if (area && [...area.children].some(item => item.matches('.metadata-entry') && item.textContent.trim() === 'Custom metadata:') && /^pmc-(?:(?:status|prop)-[a-z0-9-]+|license-ref)$/i.test(entry.querySelector('.generated > .data')?.textContent.trim() || '')) continue;
            const text = normalize(node.textContent);
            if (text.length >= 40) assert(displayed.includes(text), 'Source passage omitted: ' + node.textContent.slice(0, 80));
          }
          for (const tag of ['img', 'table', 'math']) assert(before.querySelectorAll(tag).length === after.querySelectorAll(tag).length, tag + ' count changed');
          const idList = [...after.querySelectorAll('[id]')].map(node => node.id);
          assert(idList.length === new Set(idList).size, 'Duplicate native IDs');
          for (const item of view.toc) assert(after.querySelector(`[id="${item.id}"]`), 'Missing contents target');
          const images = [...before.querySelectorAll('img')].map(image => new URL(image.getAttribute('src'), new URL(path, document.baseURI)).href).sort();
          const adoptedImages = [...after.querySelectorAll('img')].map(image => image.src).sort();
          assert(JSON.stringify(images) === JSON.stringify(adoptedImages), 'Original image URLs changed');
        } catch (error) {
          failures.push(article.pmcid + ': ' + error.message);
          if (failures.length <= 8) results.textContent += failures.at(-1) + '\n';
        }
        checked++;
        status.textContent = `Checked ${checked} of ${articles.length} preserved articles; ${failures.length} failures.`;
        await new Promise(resolve => setTimeout(resolve, 0));
      }
    }
    await Promise.all(Array.from({length:4}, worker));
    results.textContent += failures.length ? failures.join('\n') : `PASS: all ${checked} preserved articles retain their source passages, images, tables, equations, unique anchors, and section navigation.`;
    status.dataset.result = failures.length ? 'failed' : 'passed';
  } catch (error) {
    status.textContent = 'Browser checks failed';
    status.dataset.result = 'failed';
    results.textContent += error.stack;
  }
})();
