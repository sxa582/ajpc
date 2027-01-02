const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

test('compact social links have official logo assets and retain X fallback', () => {
  const root = path.join(__dirname, '..');
  const html = fs.readFileSync(path.join(root, 'index.html'), 'utf8');
  assert.match(html, /<details id="xRecentPosts" class="social-compact-posts">/);
  assert.match(html, /class="twitter-timeline"[^>]+href="https:\/\/twitter\.com\/ajpcardio"/);
  assert.ok(html.includes('href="https://x.com/ajpcardio"'));
  assert.ok(html.includes('href="https://www.linkedin.com/showcase/american-journal-of-preventive-cardiology/posts/"'));
  assert.ok(html.includes('src="assets/x-logo.svg"'));
  assert.ok(html.includes('src="assets/linkedin-in-logo.png"'));
  assert.ok(fs.existsSync(path.join(root, 'assets/x-logo.svg')));
  assert.ok(fs.existsSync(path.join(root, 'assets/linkedin-in-logo.png')));
  assert.ok(!html.includes('src="https://platform.twitter.com/widgets.js"'));
});

test('X timeline is loaded only after expansion, at most once', () => {
  let toggle, added = [];
  const posts = {open:false, addEventListener(name, fn) { if (name === 'toggle') toggle = fn; }};
  const document = {
    querySelector() {return null;},
    getElementById(id) {return id === 'xRecentPosts' ? posts : added.find(x=>x.id===id);},
    createElement() {return {addEventListener() {}};},
    head:{appendChild(script){added.push(script);}}
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../assets/sidebar.js'), 'utf8'), {document});
  assert.equal(added.length, 0);
  posts.open = true;
  toggle();
  toggle();
  assert.equal(added.length, 1);
  assert.equal(added[0].src, 'https://platform.twitter.com/widgets.js');
});
