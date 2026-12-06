const { test } = require('node:test');
const assert = require('node:assert/strict');
const { citationRIS, safeURL } = require('../assets/article-utils.js');

test('RIS export preserves author names and bibliographic fields', () => {
  const result = citationRIS({ title: 'A study', journal: 'AJPC', published: '2026-12-01', volume: '30', articleNumber: '101790', doi: '10.1/example', authors: [{ given: 'Jane A.', surname: 'Smith' }] });
  assert.match(result, /AU  - Smith, Jane A\./);
  assert.match(result, /DO  - 10\.1\/example/);
  assert.match(result, /PY  - 2026/);
  assert.ok(result.endsWith('ER  - \r\n'));
});

test('unsafe URLs are rejected while article and email links remain usable', () => {
  assert.equal(safeURL('javascript:alert(1)', 'https://example.org/'), null);
  assert.equal(safeURL('data:text/html,unsafe', 'https://example.org/'), null);
  assert.equal(safeURL('mailto:editor@example.org', 'https://example.org/', true), 'mailto:editor@example.org');
  assert.equal(safeURL('/article.html?pmcid=PMC1', 'https://example.org/'), 'https://example.org/article.html?pmcid=PMC1');
});
