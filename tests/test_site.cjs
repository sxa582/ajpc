const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

async function page(hash = '', options = {}) {
  const element = () => ({ value: '', textContent: '', innerHTML: '', open: false, listeners: {},
    addEventListener(event, handler) {
      const previous = this.listeners[event];
      this.listeners[event] = previous ? (...args) => { previous(...args); handler(...args); } : handler;
    },
    appendChild() {}, scrollIntoView(options) { this.scrollOptions = options; }, insertAdjacentHTML(position, html) { this.innerHTML += html; } });
  const ids = Object.fromEntries(['currentIssueThemes', 'currentIssueLabel', 'libraryGrid', 'libraryCount',
    'librarySearch', 'libraryRefinements', 'topicFilter', 'volumeFilter', 'yearFilter', 'mediaFilter', 'sortOrder', 'loadMoreArticles', 'libraryRange', 'libraryPaging', 'resetFilters', 'globalSearch', 'globalSearchInput', 'library', 'libraryStatus', 'issueTypeFilters', 'issueTopicFilter', 'issueResultCount', 'heroIssueDate'].map(id => [id, element()]));
  for (const [id,value] of Object.entries(options.restored || {})) ids[id].value=value;
  const nav = element();
  const topic = element();
  topic.dataset = { topic: 'Lipids & Atherosclerosis' };
  const document = {
    getElementById: id => ids[id] || null,
    querySelector: () => null,
    querySelectorAll: selector => selector === '[data-topic]' ? [topic] : selector === 'a[href="#library"]' ? [nav, topic] : [],
    addEventListener() {}, createElement: element,
  };
  const window = { AJPCArticleUtils:require('../assets/article-utils.js'), location: { hash, search: options.query || '' }, matchMedia:()=>({matches:!!options.reducedMotion}), addEventListener() {} };
  const articles = options.articles || [
    { pmcid: 'PMC1', title: 'Current lipid research', volume: '30', theme: 'Lipids & Atherosclerosis' },
    { pmcid: 'PMC2', title: 'Future diabetes research', volume: '31', theme: 'Obesity & Metabolism' },
  ];
  const data = { articles, currentVolume: '30', currentIssueDate: '2026-12-01', forthcomingVolumes: ['31'], generatedAt: '2026-12-05T16:34:00Z' };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../assets/site.js'), 'utf8'), {
    document, window, Intl, Date, URLSearchParams, console: { ...console, error() {} },
    fetch: async url => ({ ok: !options.failIndex || url.includes('podcasts'), status: 503, json: async () => url.includes('podcasts') ? (options.podcasts || {}) : data }),
  });
  await new Promise(resolve => setImmediate(resolve));
  return { ids, window, nav, topic };
}

test('global search opens the library and reveals matching articles', async () => {
  const { ids, window } = await page();
  ids.globalSearchInput.value = 'diabetes';
  ids.globalSearch.listeners.submit({ preventDefault() {} });
  assert.equal(window.location.hash, '#library');
  assert.equal(ids.libraryGrid.hidden, false);
  assert.match(ids.libraryGrid.innerHTML, /Future diabetes research/);
  assert.doesNotMatch(ids.libraryGrid.innerHTML, /Current lipid research/);
});

test('library navigation leaves results empty and topic navigation applies a search', async () => {
  const { ids, window, nav, topic } = await page();
  nav.listeners.click();
  assert.equal(window.location.hash, '#library');
  assert.equal(ids.libraryGrid.hidden, true);
  topic.listeners.click();
  assert.equal(ids.libraryGrid.hidden, false);
  assert.equal(ids.topicFilter.value, 'Lipids & Atherosclerosis');
  assert.match(ids.libraryGrid.innerHTML, /Current lipid research/);
  assert.doesNotMatch(ids.libraryGrid.innerHTML, /Future diabetes research/);
});

test('library starts without articles, including hash links and sort changes', async () => {
  const {ids}=await page('#library');
  assert.equal(ids.libraryGrid.hidden,true);
  assert.equal(ids.libraryGrid.innerHTML,'');
  assert.equal(ids.libraryPaging.hidden,true);
  assert.equal(ids.libraryCount.hidden,true);
  assert.equal(ids.libraryRefinements.hidden,true);
  ids.sortOrder.value='title';ids.sortOrder.listeners.change({});
  assert.equal(ids.libraryGrid.innerHTML,'');
});

test('an unavailable index replaces loading messages and offers the publisher library', async () => {
  const { ids } = await page('', { failIndex: true });
  assert.equal(ids.libraryCount.textContent, 'Unavailable');
  assert.equal(ids.libraryGrid.hidden, false);
  assert.match(ids.libraryStatus.textContent, /temporarily unavailable/);
  assert.match(ids.libraryGrid.innerHTML, /https:\/\/www.sciencedirect.com\/journal\/american-journal-of-preventive-cardiology\/issues/);
});

test('current issue excludes forthcoming articles and labels its collection date', async () => {
  const { ids } = await page();
  assert.match(ids.currentIssueThemes.innerHTML, /Current lipid research/);
  assert.doesNotMatch(ids.currentIssueThemes.innerHTML, /Future diabetes research/);
  assert.equal(ids.currentIssueLabel.textContent, 'Volume 30 · December 2026');
  assert.equal(ids.libraryStatus.textContent, '');
  assert.equal(ids.libraryStatus.hidden, true);
});

test('global search clears topic filters and topic navigation clears old searches', async () => {
  const { ids, topic } = await page();
  ids.librarySearch.value = 'diabetes';
  topic.listeners.click();
  assert.equal(ids.librarySearch.value, 'Lipids & Atherosclerosis');
  ids.globalSearchInput.value = 'diabetes';
  ids.globalSearch.listeners.submit({ preventDefault() {} });
  assert.equal(ids.topicFilter.value, '');
  assert.match(ids.libraryGrid.innerHTML, /Future diabetes research/);
});

test('library pagination appends cards and resets when filters change', async () => {
  const articles = Array.from({ length: 25 }, (_, index) => ({ pmcid: `PMC${index + 1}`, title: `Paper ${index + 1}`, volume: index < 10 ? '30' : '31', published: '2026-12-01' }));
  const { ids } = await page('', { articles });
  ids.librarySearch.value='Paper';ids.librarySearch.listeners.input({});
  assert.equal((ids.libraryGrid.innerHTML.match(/class="library-card"/g) || []).length, 18);
  ids.loadMoreArticles.listeners.click();
  assert.equal((ids.libraryGrid.innerHTML.match(/class="library-card"/g) || []).length, 25);
  assert.equal(ids.loadMoreArticles.hidden, true);
  ids.volumeFilter.value = '30';
  ids.volumeFilter.listeners.change({});
  assert.equal((ids.libraryGrid.innerHTML.match(/class="library-card"/g) || []).length, 10);
});

test('search finds full author names and DOI URLs, and audio filter excludes stale episodes', async () => {
  const articles = [{ pmcid: 'PMC1', title: 'Paper', authorNames: ['Jane', 'A fifth coauthor'], doi: '10.1/example', contentHash: 'current' }];
  const { ids } = await page('', { articles, podcasts: { PMC1: { sourceHash: 'old', audio: 'old.mp3' } } });
  ids.librarySearch.value = 'fifth coauthor';
  ids.librarySearch.listeners.input({});
  assert.equal(ids.libraryCount.textContent, '1 article');
  ids.librarySearch.value = 'https://doi.org/10.1/example';
  ids.librarySearch.listeners.input({});
  assert.equal(ids.libraryCount.textContent, '1 article');
  ids.mediaFilter.value = 'audio';
  ids.mediaFilter.listeners.change({});
  assert.equal(ids.libraryCount.textContent, '0 articles');
});


test('issue type counts are derived from the current volume and combine with topic selection', async () => {
  const articles = [
    {pmcid:'PMC1',title:'A research paper',articleType:'Research Article',volume:'30',theme:'Lipids'},
    {pmcid:'PMC2',title:'A review paper',articleType:'Review Article',volume:'30',theme:'Lipids'},
    {pmcid:'PMC3',title:'Another research paper',articleType:'Research Article',volume:'30',theme:'Hypertension'},
    {pmcid:'PMC4',title:'Forthcoming research',articleType:'Research Article',volume:'31',theme:'Lipids'}
  ];
  const {ids} = await page('',{articles});
  assert.match(ids.issueTypeFilters.innerHTML,/All articles \(3\)/);
  assert.match(ids.issueTypeFilters.innerHTML,/Research \(2\)/);
  assert.match(ids.issueTypeFilters.innerHTML,/Reviews \(1\)/);
  assert.match(ids.issueTypeFilters.innerHTML,/data-issue-type="Research Article" aria-pressed="true"/);
  assert.ok(ids.issueTypeFilters.innerHTML.indexOf('Research (2)')<ids.issueTypeFilters.innerHTML.indexOf('All articles (3)'));
  assert.doesNotMatch(ids.currentIssueThemes.innerHTML,/A review paper|Forthcoming research/);
  ids.issueTypeFilters.listeners.click({target:{closest:()=>({dataset:{issueType:'Research Article'}})}});
  assert.match(ids.currentIssueThemes.innerHTML,/A research paper/);
  assert.doesNotMatch(ids.currentIssueThemes.innerHTML,/A review paper|Forthcoming research/);
  ids.issueTopicFilter.value='Hypertension';
  ids.issueTopicFilter.listeners.change();
  assert.match(ids.currentIssueThemes.innerHTML,/Another research paper/);
  assert.doesNotMatch(ids.currentIssueThemes.innerHTML,/A research paper/);
  assert.equal(ids.issueResultCount.textContent,'1 of 3 papers');
});

test('header search and audio deep links restore useful library filters', async () => {
  const search = await page('#library',{query:'?q=diabetes'});
  assert.equal(search.ids.libraryGrid.hidden,false);
  assert.match(search.ids.libraryGrid.innerHTML,/Future diabetes research/);
  assert.doesNotMatch(search.ids.libraryGrid.innerHTML,/Current lipid research/);
  const audio = await page('#library',{query:'?format=audio'});
  assert.equal(audio.ids.mediaFilter.value,'audio');
  assert.equal(audio.ids.libraryCount.textContent,'0 articles');
});


test('search respects reduced-motion preferences when revealing the library', async () => {
  const {ids}=await page('',{reducedMotion:true});
  ids.globalSearchInput.value='lipid';
  ids.globalSearch.listeners.submit({preventDefault(){}});
  assert.equal(ids.library.scrollOptions.behavior,'auto');
});

test('clearing search or resetting filters hides results again', async () => {
  const {ids}=await page();
  ids.librarySearch.value='lipid';ids.librarySearch.listeners.input({});
  assert.match(ids.libraryGrid.innerHTML,/Current lipid research/);
  ids.librarySearch.value='  ';ids.librarySearch.listeners.input({});
  assert.equal(ids.libraryGrid.innerHTML,'');
  assert.equal(ids.libraryGrid.hidden,true);
  ids.volumeFilter.value='31';ids.volumeFilter.listeners.change({});
  assert.equal(ids.libraryGrid.innerHTML,'');
  ids.librarySearch.value='diabetes';ids.librarySearch.listeners.input({});
  assert.match(ids.libraryGrid.innerHTML,/Future diabetes research/);
  ids.resetFilters.listeners.click();
  assert.equal(ids.libraryGrid.innerHTML,'');
  assert.equal(ids.libraryPaging.hidden,true);
});

test('restored form values cannot populate the library on a fresh visit', async () => {
  const {ids}=await page('',{restored:{librarySearch:'diabetes',volumeFilter:'31'}});
  assert.equal(ids.librarySearch.value,'');
  assert.equal(ids.volumeFilter.value,'');
  assert.equal(ids.libraryGrid.innerHTML,'');
  assert.equal(ids.libraryRefinements.hidden,true);
});

test('an issue link supplies an explicit search term as well as its volume', async () => {
  const {ids}=await page('#library',{query:'?volume=31'});
  assert.equal(ids.librarySearch.value,'Volume 31');
  assert.match(ids.libraryGrid.innerHTML,/Future diabetes research/);
  assert.doesNotMatch(ids.libraryGrid.innerHTML,/Current lipid research/);
});

test('empty or unknown volume links do not turn into an all-articles search', async () => {
  for (const query of ['?volume=','?volume=unknown']) {
    const {ids}=await page('#library',{query});
    assert.equal(ids.librarySearch.value,'');
    assert.equal(ids.libraryGrid.innerHTML,'');
    assert.equal(ids.libraryCount.hidden,true);
  }
});
