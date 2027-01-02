const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

test('both official social logo links share a single compact homepage card', () => {
  const root = path.join(__dirname, '..');
  const html = fs.readFileSync(path.join(root, 'index.html'), 'utf8');
  const card = html.match(/<div class="social-follow-card"[\s\S]*?(?=<div class="sidebar-journal-note")/)?.[0];
  assert.ok(card);
  assert.equal((html.match(/class="social-follow-card"/g)||[]).length, 1);
  assert.ok(card.includes('href="https://x.com/ajpcardio"'));
  assert.ok(card.includes('href="https://www.linkedin.com/showcase/american-journal-of-preventive-cardiology/posts/"'));
  assert.ok(card.includes('src="assets/x-logo.svg"'));
  assert.ok(card.includes('src="assets/linkedin-in-logo.png"'));
  assert.ok(fs.existsSync(path.join(root, 'assets/x-logo.svg')));
  assert.ok(fs.existsSync(path.join(root, 'assets/linkedin-in-logo.png')));
});

test('no X timeline, disclosure, or third-party widget script remains', () => {
  const root = path.join(__dirname, '..');
  const html = fs.readFileSync(path.join(root, 'index.html'), 'utf8');
  const sidebar = fs.readFileSync(path.join(root, 'assets/sidebar.js'), 'utf8');
  for (const text of [html, sidebar]) {
    assert.ok(!text.includes('platform.twitter.com/widgets.js'));
    assert.ok(!text.includes('xRecentPosts'));
    assert.ok(!text.includes('twitter-timeline'));
  }
});
