const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function page(size = 45) {
  const element = () => ({hidden: false, value: '', textContent: '', listeners: {}, addEventListener(name, action) { this.listeners[name] = action; }});
  const rows = Array.from({length: size}, (_, i) => {
    const heading = {focused: false, focus() {this.focused = true;}, scrollIntoView() {}};
    return {...element(), textContent: 'Article ' + i + ' Author ' + (i % 2 ? 'Ana' : 'Jürgen') + ' Volume 31', heading, querySelector() {return heading;}};
  });
  const ids = {
    'rss-articles': {querySelectorAll: () => rows},
    'rss-search': element(), 'rss-count': element(), 'rss-show-more': element(), 'rss-controls': {...element(), hidden:true}
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../assets/in-press.js'), 'utf8'), {
    document: {getElementById: id => ids[id] || null}, Set
  });
  return {ids, rows, visible: () => rows.filter(row => !row.hidden)};
}

test('first twenty records are shown and remaining feed entries are available', () => {
  const p = page();
  assert.equal(p.visible().length, 20);
  assert.equal(p.ids['rss-controls'].hidden, false);
  assert.equal(p.ids['rss-count'].textContent, 'Showing 20 of 45 articles');
  p.ids['rss-show-more'].listeners.click();
  assert.equal(p.visible().length, 40);
  assert.equal(p.rows[20].heading.focused, true);
  p.ids['rss-show-more'].listeners.click();
  assert.equal(p.visible().length, 45);
  assert.equal(p.ids['rss-show-more'].hidden, true);
});
test('search includes full author names and returns results beyond the first page', () => {
  const p = page();
  p.ids['rss-search'].value = 'jürgen';
  p.ids['rss-search'].listeners.input();
  assert.equal(p.visible().length, 20);
  assert.equal(p.ids['rss-count'].textContent, 'Showing 20 of 23 matching articles');
  p.ids['rss-show-more'].listeners.click();
  assert.equal(p.visible().length, 23);
  p.ids['rss-search'].value = 'Article 44';
  p.ids['rss-search'].listeners.input();
  assert.equal(p.visible().length, 1);
  assert.equal(p.visible()[0], p.rows[44]);
});
test('no results and clearing the query work without discarding records', () => {
  const p = page();
  p.ids['rss-search'].value = 'No such article';
  p.ids['rss-search'].listeners.input();
  assert.equal(p.visible().length, 0);
  assert.match(p.ids['rss-count'].textContent, /No matching/);
  assert.equal(p.ids['rss-show-more'].hidden, true);
  p.ids['rss-search'].value = '';
  p.ids['rss-search'].listeners.input();
  assert.equal(p.visible().length, 20);
});
test('small lists do not show an unnecessary more button', () => {
  const p = page(7);
  assert.equal(p.visible().length, 7);
  assert.equal(p.ids['rss-show-more'].hidden, true);
});
test('secondary-page navigation routes Articles in Press to the local page', () => {
  const links = [{href:'publisher', removeAttribute(name) { delete this[name]; }, setAttribute(name, value) {this[name] = value;}, target:'_blank', rel:'noopener'}];
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../assets/navigation.js'), 'utf8'), {
    document: {body: {dataset: {page:'article'}}, querySelectorAll: () => links, querySelector: () => null}
  });
  assert.equal(links[0].href, 'articles-in-press.html');
  assert.equal(links[0].target, undefined);
});
