const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const code = fs.readFileSync(path.join(__dirname, '../assets/analytics.js'), 'utf8');

function run(initial = null, host = 'ajpcardio.com') {
  const nodes = [], documentEvents = {}, windowEvents = {};
  let value = initial;
  function element(tag) {
    return {tagName:tag.toUpperCase(), hidden:false, events:{}, children:[],
      appendChild(child) { this.children.push(child); nodes.push(child); },
      prepend(child) { this.children.unshift(child); nodes.push(child); },
      setAttribute() {}, addEventListener(type, fn) { this.events[type] = fn; },
      scrollIntoView() {}, querySelector() { return {focus() {}}; }};
  }
  const head = element('head'), body = element('body'), footer = element('footer');
  const document = {head, body, cookie:'', referrer:'https://www.google.com/search?q=private',
    createElement:element, getElementById(id) { return nodes.find(node=>node.id === id); },
    querySelector(selector) { return selector === 'footer .footer-bottom' ? footer : null; },
    addEventListener(name, fn) { documentEvents[name] = fn; }};
  const localStorage = {getItem:()=>value, setItem:(k,v)=>{value=v;}};
  const window = {location:{hostname:host, origin:'https://'+host, pathname:'/briefings.html', href:'https://'+host+'/briefings.html?search=secret#private'},
    addEventListener(name,fn) {windowEvents[name] = fn;}};
  vm.runInNewContext(code,{document, window, localStorage, URL, Date, WeakSet});
  const getNode = id => nodes.find(n => n.id === id);
  const calls = () => Array.from(window.dataLayer || [], a=>Array.from(a));
  function choose(v) {getNode('ajpcAnalyticsNotice').events.click({target:{closest:()=>({dataset:{analyticsChoice:v}})}});}
  const media = tagName => ({tagName, currentSrc:'https://github.com/sxa582/ajpc/releases/download/test/PMC12345.mp3',getAttribute:()=>null});
  function click(href,download=false){documentEvents.click({target:{closest:()=>({href,hasAttribute:()=>download})}});}
  return {window, nodes, getNode, calls, choose, media, click, documentEvents, windowEvents, stored:()=>value};
}

test('no Google tag, event or cookie consent before opt-in; opting out remains silent',()=>{
  const app=run();
  assert.equal(app.getNode('ajpcGoogleTag'),undefined);
  assert.equal(app.getNode('ajpcAnalyticsNotice').hidden,false);
  app.click('https://open.spotify.com/show/123');
  assert.equal(app.calls().length,0);
  app.choose('deny');
  assert.equal(app.stored(),'deny');
  assert.equal(app.getNode('ajpcGoogleTag'),undefined);
  assert.equal(app.calls().length,0);
  assert.equal(run('deny').getNode('ajpcAnalyticsNotice').hidden,true);
});
test('opt-in loads one tag, emits one sanitized pageview, and keeps ads disabled',()=>{
  const app=run();
  app.choose('allow');
  app.choose('allow');
  assert.equal(app.nodes.filter(n=>n.id==='ajpcGoogleTag').length,1);
  assert.equal(app.getNode('ajpcGoogleTag').src,'https://www.googletagmanager.com/gtag/js?id=G-L12NTH2P69');
  const calls=app.calls();
  const config=calls.find(c=>c[0]==='config')[2];
  assert.equal(config.allow_google_signals,false);
  assert.equal(config.allow_ad_personalization_signals,false);
  assert.equal(config.send_page_view,false);
  const events=calls.filter(c=>c[0]==='event'&&c[1]==='page_view');
  assert.equal(events.length,1);
  assert.equal(events[0][2].page_location,'https://ajpcardio.com/briefings.html');
  assert.equal(events[0][2].page_referrer,'https://www.google.com');
  assert.ok(!JSON.stringify(calls).includes('secret'));
  assert.ok(!JSON.stringify(calls).includes('private'));
  assert.ok(run('allow').getNode('ajpcGoogleTag'));
});
test('media events and outbound clicks use only public identifiers and stop on withdrawal',()=>{
  const app=run('allow');
  const a=app.media('AUDIO'), v=app.media('VIDEO');
  for(const media of [a,v]){
    app.documentEvents.playing({target:media});
    app.documentEvents.playing({target:media});
    app.documentEvents.ended({target:media});
  }
  app.click('https://open.spotify.com/show/123?private=secret');
  app.click('https://www.sciencedirect.com/article/xyz');
  app.click('https://github.com/test/ep.mp3',true);
  const names=app.calls().filter(c=>c[0]==='event').map(c=>c[1]);
  assert.deepEqual(names,['page_view','briefing_start','briefing_complete','explainer_start','explainer_complete','spotify_click','sciencedirect_click','briefing_download']);
  assert.ok(app.calls().some(c=>c[2]?.content_id==='PMC12345'));
  app.choose('deny');
  app.click('https://open.spotify.com/show/123');
  app.documentEvents.playing({target:app.media('AUDIO')});
  assert.equal(app.window['ga-disable-G-L12NTH2P69'],true);
  assert.equal(app.calls().filter(c=>c[0]==='event').length,names.length);
  assert.ok(!JSON.stringify(app.calls()).includes('secret'));
});
test('no tracking or notice on other hosts',()=>{
  const app=run('allow','example.com');
  assert.equal(app.getNode('ajpcGoogleTag'),undefined);
  assert.equal(app.getNode('ajpcAnalyticsNotice'),undefined);
});
