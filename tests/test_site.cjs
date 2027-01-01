const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

async function page(hash = '', options = {}) {
  const element = () => ({ value: '', textContent: '', innerHTML: '', open: false, listeners: {}, attributes: {},
    setAttribute(name, value) { this.attributes[name] = value; }, getAttribute(name) { return this.attributes[name]; },
    classList: {toggle() {}}, querySelectorAll() { return []; },
    addEventListener(event, handler) {
      const previous = this.listeners[event];
      this.listeners[event] = previous ? (...args) => { previous(...args); handler(...args); } : handler;
    },
    appendChild() {}, scrollIntoView(options) { this.scrollOptions = options; }, insertAdjacentHTML(position, html) { this.innerHTML += html; } });
  const ids = Object.fromEntries(['currentIssueThemes', 'currentIssueLabel', 'libraryGrid', 'libraryCount',
    'librarySearch', 'topicFilter', 'volumeFilter', 'yearFilter', 'mediaFilter', 'sortOrder', 'loadMoreArticles', 'libraryRange', 'libraryPaging', 'resetFilters', 'globalSearch', 'globalSearchInput', 'library', 'libraryStatus', 'issueVolumeFilters', 'issueTypeFilters', 'issueTopicFilter', 'issueResultCount', 'heroIssueDate', 'heroIssueLabel', 'showIssueArticles', 'currentIssueHeading'].map(id => [id, element()]));
  const nav = element();
  const topic = element();
  topic.dataset = { topic: 'Lipids & Atherosclerosis' };
  const documentListeners = {};
  const document = {
    getElementById: id => ids[id] || options.elements?.[id] || null,
    querySelector: () => null,
    querySelectorAll: selector => selector === '[data-topic]' ? [topic] : selector === 'a[href="#library"]' ? [nav, topic] : selector === '[data-podcast-target]' ? (options.podcastButtons || []) : selector === 'audio' ? (options.audios || []) : [],
    addEventListener(type, handler) { (documentListeners[type] ||= []).push(handler); }, createElement: element,
  };
  const window = { AJPCArticleUtils:require('../assets/article-utils.js'), AJPCBrowseState:require('../assets/browse-state.js'), location: { hash, search: options.query || '' }, matchMedia:()=>({matches:!!options.reducedMotion}), addEventListener() {} };
  window.history = {replaceState(state, title, path) { const url = new URL(path, 'https://example.org/ajpc/'); window.location.hash = url.hash; window.location.search = url.search; }};
  const articles = options.articles || [
    { pmcid: 'PMC1', title: 'Current lipid research', volume: '30', theme: 'Lipids & Atherosclerosis' },
    { pmcid: 'PMC2', title: 'Future diabetes research', volume: '31', theme: 'Obesity & Metabolism' },
  ];
  const data = { articles, currentVolume: options.currentVolume || '30', currentIssueDate: options.currentIssueDate || '2026-12-01', forthcomingVolumes: ['31'], generatedAt: '2026-12-05T16:34:00Z' };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../assets/site.js'), 'utf8'), {
    document, window, Intl, Date, URLSearchParams, console: { ...console, error() {} },
    fetch: async url => ({ ok: !options.failIndex || url.includes('podcasts'), status: 503, json: async () => url.includes('podcasts') ? (options.podcasts || {}) : data }),
  });
  await new Promise(resolve => setImmediate(resolve));
  return { ids, window, nav, topic, documentListeners };
}

function playbackFixture() {
  const status = {hidden: true, textContent: ''};
  const classes = new Set();
  const button = {dataset: {podcastTarget: 'issue-podcast-PMC1', podcastTitle: 'Example paper'}, attributes: {},
    setAttribute(key, value) { this.attributes[key] = value; },
    classList: {toggle(name, active) { if (active) classes.add(name); else classes.delete(name); }}};
  const audio = {paused: true, plays: 0, currentTime: 42,
    play() { this.plays++; this.paused = false; return Promise.resolve(); },
    pause() { this.paused = true; }, closest() { return panel; }};
  const panel = {id: 'issue-podcast-PMC1', hidden: true,
    querySelector(selector) { return selector === 'audio' ? audio : status; }};
  const otherAudio = {pauses: 0, pause() { this.pauses++; }};
  const options = {elements: {[panel.id]: panel}, podcastButtons: [button], audios: [audio, otherAudio]};
  return {status, button, audio, panel, otherAudio, options, classes};
}

test('headphones start playback, stop and collapse on the next click, then resume on reopening', async () => {
  const fixture = playbackFixture();
  const {documentListeners} = await page('', fixture.options);
  const click = () => documentListeners.click.forEach(handler => handler({target: {closest: () => fixture.button}}));
  click();
  assert.equal(fixture.audio.plays, 1);
  assert.equal(fixture.panel.hidden, false);
  assert.equal(fixture.button.attributes['aria-expanded'], 'true');
  assert.match(fixture.button.attributes['aria-label'], /Stop briefing and close player/);
  fixture.classes.add('playing');
  click();
  assert.equal(fixture.audio.paused, true);
  assert.equal(fixture.audio.plays, 1);
  assert.equal(fixture.panel.hidden, true);
  assert.equal(fixture.button.attributes['aria-expanded'], 'false');
  assert.equal(fixture.classes.has('playing'), false);
  assert.equal(fixture.button.attributes['aria-label'], 'Listen to the briefing for Example paper');
  click();
  assert.equal(fixture.audio.plays, 2);
  assert.equal(fixture.audio.currentTime, 42);
  assert.equal(fixture.panel.hidden, false);
});

test('headphone highlights follow actual media state and other audio pauses', async () => {
  const fixture = playbackFixture();
  const {documentListeners} = await page('', fixture.options);
  const emit = type => documentListeners[type].forEach(handler => handler({target: fixture.audio}));
  emit('play');
  assert.equal(fixture.classes.has('playing'), true);
  assert.equal(fixture.otherAudio.pauses, 1);
  emit('pause');
  assert.equal(fixture.classes.has('playing'), false);
  emit('play'); emit('ended');
  assert.equal(fixture.classes.has('playing'), false);
});

test('failed headphone playback keeps controls available and permits retry', async () => {
  const fixture = playbackFixture();
  fixture.audio.play = () => Promise.reject(new Error('Unavailable'));
  const {documentListeners} = await page('', fixture.options);
  const click = () => documentListeners.click.forEach(handler => handler({target: {closest: () => fixture.button}}));
  click();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(fixture.panel.hidden, false);
  assert.equal(fixture.status.hidden, false);
  assert.match(fixture.status.textContent, /download the MP3/);
  fixture.audio.play = () => Promise.resolve();
  click();
  assert.equal(fixture.panel.hidden, true);
  click();
  assert.equal(fixture.status.hidden, true);
});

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
  assert.equal(ids.libraryCount.textContent,'2 articles');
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

test('issue picker defaults to January, shows four adjacent issues, and filters each selected issue', async () => {
  const articles = [
    {pmcid:'PMC29',title:'October archive',articleType:'Research Article',volume:'29',issueDate:'2026-10-01'},
    {pmcid:'PMC30',title:'December research',articleType:'Research Article',volume:'30',issueDate:'2026-12-01',published:'2026-09-01'},
    {pmcid:'PMC31',title:'January research',articleType:'Research Article',volume:'31',issueDate:'2027-01-01',published:'2026-11-01',theme:'Lipids'},
    {pmcid:'PMC32',title:'February editorial',articleType:'Editorial',volume:'32',issueDate:'2027-02-01',published:'2026-10-01'},
    {pmcid:'PMC33',title:'March research',articleType:'Research Article',volume:'33',issueDate:'2027-03-01',published:'2026-12-01'}
  ];
  const {ids} = await page('', {articles,currentVolume:'31',currentIssueDate:'2027-01-01'});
  assert.match(ids.issueVolumeFilters.innerHTML,/December 2026/);
  assert.match(ids.issueVolumeFilters.innerHTML,/January 2027/);
  assert.match(ids.issueVolumeFilters.innerHTML,/February 2027/);
  assert.match(ids.issueVolumeFilters.innerHTML,/March 2027/);
  assert.doesNotMatch(ids.issueVolumeFilters.innerHTML,/October 2026/);
  assert.match(ids.issueVolumeFilters.innerHTML,/data-issue-volume="31" aria-pressed="true"/);
  assert.match(ids.currentIssueThemes.innerHTML,/January research/);
  assert.match(ids.currentIssueThemes.innerHTML,/Issue: January 2027/);
  assert.match(ids.currentIssueThemes.innerHTML,/2027;31/);
  assert.doesNotMatch(ids.currentIssueThemes.innerHTML,/December research|February editorial|March research/);
  ids.issueTopicFilter.value = 'Lipids';
  ids.issueVolumeFilters.listeners.click({target:{closest:()=>({dataset:{issueVolume:'32'}})}});
  assert.match(ids.currentIssueThemes.innerHTML,/February editorial/);
  assert.doesNotMatch(ids.currentIssueThemes.innerHTML,/January research/);
  assert.equal(ids.currentIssueLabel.textContent,'Volume 32 · February 2027');
  assert.equal(ids.heroIssueLabel.textContent,'Selected issue');
  assert.equal(ids.issueTopicFilter.value,'');
  assert.match(ids.issueTypeFilters.innerHTML,/Editorials \(1\)/);
  ids.issueVolumeFilters.listeners.click({target:{closest:()=>({dataset:{issueVolume:'33'}})}});
  assert.match(ids.currentIssueThemes.innerHTML,/March research/);
  assert.match(ids.issueTypeFilters.innerHTML,/Research \(1\)/);
});

test('journal cover appears beside the editor message without an outdated issue caption', () => {
  const html=fs.readFileSync(path.join(__dirname, '../index.html'), 'utf8');
  assert.match(html, /<summary class="editor-message-summary"><img class="editor-message-cover"/);
  assert.doesNotMatch(html, /Previous issue cover|Browse the October issue/);
  assert.match(html, /id="issueVolumeFilters"/);
});

test('issue expansion toggles controls without rebuilding existing players', async () => {
  const articles=Array.from({length:22},(_,i)=>({pmcid:`PMC${i+1}`,title:`Paper ${i+1}`,volume:'30',articleType:'Research Article'}));
  const {ids}=await page('',{articles});
  const original=ids.currentIssueThemes.innerHTML;
  assert.equal(ids.showIssueArticles.textContent,'Show all 22 research articles');
  ids.showIssueArticles.listeners.click();
  assert.equal(ids.currentIssueThemes.innerHTML,original);
  assert.equal(ids.showIssueArticles.getAttribute('aria-expanded'),'true');
  ids.showIssueArticles.listeners.click();
  assert.equal(ids.currentIssueThemes.innerHTML,original);
  assert.equal(ids.showIssueArticles.getAttribute('aria-expanded'),'false');
});

test('restored search keeps filters, sorting, pagination and a safe article return link', async () => {
  const articles=Array.from({length:45},(_,i)=>({pmcid:`PMC${i+1}`,title:`Paper ${i+1}`,volume:'30',published:'2026-06-01',theme:'General Prevention'}));
  const {ids,window}=await page('#library',{articles,query:'?q=Paper&topic=General+Prevention&volume=30&year=2026&sort=title&limit=36'});
  assert.equal((ids.libraryGrid.innerHTML.match(/class="library-card"/g)||[]).length,36);
  assert.equal(ids.yearFilter.value,'2026');
  assert.equal(ids.sortOrder.value,'title');
  const href=ids.libraryGrid.innerHTML.match(/href="([^"]*return=[^"]*)"/)[1].replaceAll('&amp;','&');
  const destination=new URL(href,'https://example.org/ajpc/');
  const back=new URL(destination.searchParams.get('return'),'https://example.org/ajpc/');
  assert.equal(back.searchParams.get('q'),'Paper');
  assert.equal(back.searchParams.get('topic'),'General Prevention');
  assert.equal(back.searchParams.get('limit'),'36');
  ids.librarySearch.value='different'; ids.librarySearch.listeners.input({});
  assert.equal(new URLSearchParams(window.location.search).get('limit'),null);
});

test('global search clears topic filters and topic navigation clears old searches', async () => {
  const { ids, topic } = await page();
  ids.librarySearch.value = 'diabetes';
  topic.listeners.click();
  assert.equal(ids.librarySearch.value, '');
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
  assert.match(ids.libraryGrid.innerHTML,/Future diabetes research/);
  ids.resetFilters.listeners.click();
  assert.equal(ids.libraryGrid.innerHTML,'');
  assert.equal(ids.libraryPaging.hidden,true);
});
