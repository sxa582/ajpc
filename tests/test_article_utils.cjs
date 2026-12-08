const { test } = require('node:test');
const assert = require('node:assert/strict');
const { citationRIS, safeURL, licenseMessage, allowsAutomatedBriefing } = require('../assets/article-utils.js');
const {audioURL, allowsRecording} = require('../assets/article-utils.js');
const {videoURL, allowsVideo} = require('../assets/article-utils.js');
const {articlePath} = require('../assets/article-utils.js');
const {pdfURL} = require('../assets/article-utils.js');

test('PDF access uses the versioned PMC source and rejects malformed identifiers', () => {
  assert.equal(pdfURL({pmcidVersion:'PMC10037181.1'}),'https://pmc-oa-opendata.s3.amazonaws.com/PMC10037181.1/PMC10037181.1.pdf');
  for (const version of ['', 'PMC1', 'PMC1.1/../../evil', 'https://evil.test', 'PMC1.1"']) assert.equal(pdfURL({pmcidVersion:version}),null);
});

test('article paths use static preview pages and reject invalid identifiers', () => {
  assert.equal(articlePath('PMC13632076'),'article-PMC13632076.html');
  assert.equal(articlePath('pmc1'),'article-PMC1.html');
  assert.equal(articlePath('../PMC1'),null);
  assert.equal(articlePath('PMC1" onclick="alert(1)'),null);
});

test('video companions use verified release URLs and hide stale source versions', () => {
  const article = {contentHash:'source'};
  const video = {sourceHash:'source',video:'https://github.com/sxa582/ajpc/releases/download/ajpc-explainers/PMC1-checksum.mp4'};
  assert.equal(allowsVideo(article,video),true);
  assert.equal(allowsVideo(article,{...video,sourceHash:'old'}),false);
  assert.equal(allowsVideo(article,{...video,available:false}),false);
  assert.equal(allowsVideo(undefined,video),false);
  assert.equal(videoURL(video.video.replace('ajpc-explainers','other-release')),null);
  assert.equal(videoURL(video.video.replace('https:','http:')),null);
});

test('supplied release audio is source-matched and confined to the audio release', () => {
  const article = {license:'CC BY-NC-ND 4.0',contentHash:'current'};
  const recording = {audio:'https://github.com/sxa582/ajpc/releases/download/ajpc-briefings/PMC1-supplied.mp3',ownerProvided:true,permissionBasis:'owner-instruction',sourceHash:'current'};
  assert.equal(allowsRecording(article,recording),true);
  assert.equal(allowsRecording(article,{...recording,sourceHash:'stale'}),false);
  assert.equal(allowsRecording(article,{...recording,available:false}),false);
  assert.equal(allowsAutomatedBriefing(article,recording),false);
  assert.equal(audioURL(recording.audio.replace('github.com','evil.example')),null);
  assert.equal(audioURL(recording.audio + '?redirect=1'),null);
});

test('RIS export preserves author names and bibliographic fields', () => {
  const result = citationRIS({ title: 'A study', journal: 'AJPC', published: '2026-12-01', volume: '30', articleNumber: '101790', doi: '10.1/example', authors: [{ given: 'Jane A.', surname: 'Smith' }] });
  assert.match(result, /AU  - Smith, Jane A\./);
  assert.match(result, /DO  - 10\.1\/example/);
  assert.match(result, /PY  - 2026/);
  assert.ok(result.endsWith('ER  - \r\n'));
});

test('reuse notices retain noncommercial and no-derivatives restrictions', () => {
  assert.match(licenseMessage({license:'CC BY-NC-ND 4.0'}), /Sharing adaptations is not permitted/);
  assert.match(licenseMessage({license:'CC BY-NC 4.0'}), /noncommercial purposes/);
  assert.equal(allowsAutomatedBriefing({license:'CC BY-NC-ND 4.0'}), false);
  assert.equal(allowsAutomatedBriefing({license:'CC BY-NC 4.0'}), false);
  assert.equal(allowsAutomatedBriefing({license:'CC BY 4.0'}), true);
});

test('unsafe URLs are rejected while article and email links remain usable', () => {
  assert.equal(safeURL('javascript:alert(1)', 'https://example.org/'), null);
  assert.equal(safeURL('data:text/html,unsafe', 'https://example.org/'), null);
  assert.equal(safeURL('mailto:editor@example.org', 'https://example.org/', true), 'mailto:editor@example.org');
  assert.equal(safeURL('/article.html?pmcid=PMC1', 'https://example.org/'), 'https://example.org/article.html?pmcid=PMC1');
});

test('owner instruction applies only to a generated briefing for this source version', () => {
  const article = {license:'CC BY-NC-ND 4.0',contentHash:'current'};
  const briefing = {aiGenerated:true,permissionBasis:'owner-instruction',sourceHash:'current'};
  assert.equal(allowsAutomatedBriefing(article,briefing),true);
  assert.equal(allowsAutomatedBriefing(article,{...briefing,sourceHash:'old'}),false);
  assert.equal(allowsAutomatedBriefing(article,{...briefing,aiGenerated:false}),false);
  assert.equal(allowsAutomatedBriefing(article,{...briefing,permissionBasis:undefined}),false);
});
