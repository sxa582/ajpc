const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

test('research explainer branding updates legacy generated pages without rewriting other labels', () => {
  const links = [{textContent: 'Video Explainers'}, {textContent: 'Video explainers'}, {textContent: 'Other label'}, {}];
  const document = {
    querySelectorAll(selector) { return selector.includes('videos.html') ? links : []; },
    querySelector() { return null; }
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../assets/navigation.js'), 'utf8'), {document});
  assert.deepEqual(links.map(link => link.textContent), ['Research Explainers', 'Research Explainers', 'Other label', undefined]);
});

test('AJPC Briefing branding updates existing generated article and abstract pages', () => {
  const links = [{textContent: 'Audio Briefings'}, {textContent: 'Audio briefings'}, {textContent: 'Other label'}, {}];
  const document = {
    querySelectorAll(selector) { return selector.includes('briefings.html') ? links : []; },
    querySelector() { return null; }
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../assets/navigation.js'), 'utf8'), {document});
  assert.deepEqual(links.map(link => link.textContent), ['AJPC Briefing', 'AJPC Briefing', 'Other label', undefined]);
});
