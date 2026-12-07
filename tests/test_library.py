import importlib
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
pmc = importlib.import_module('import_pmc')
content = importlib.import_module('briefing_content')
policy = importlib.import_module('content_policy')
media = importlib.import_module('release_media')


class LibraryIntegrityTests(unittest.TestCase):
    def test_published_files_stay_within_pages_capacity(self):
        excluded = {'.git', '.qa', '__pycache__', '.venv'}
        size = sum(path.stat().st_size for path in ROOT.rglob('*') if path.is_file() and not excluded.intersection(path.relative_to(ROOT).parts))
        self.assertLess(size, 900 * 1024 ** 2, 'The site is approaching GitHub Pages capacity')

    def test_published_library_has_readable_articles_and_valid_local_figures(self):
        payload = json.loads((ROOT / 'data' / 'articles.json').read_text(encoding='utf-8'))
        self.assertTrue(payload['articles'])
        ids = [entry['pmcid'] for entry in payload['articles']]
        self.assertEqual(len(ids), len(set(ids)))
        checked = set()
        for pmcid in ids:
            with self.subTest(pmcid=pmcid):
                article = json.loads((ROOT / 'data' / 'articles' / f'{pmcid}.json').read_text(encoding='utf-8'))
                self.assertEqual(article['pmcid'], pmcid)
                self.assertEqual(article['journal'], 'American Journal of Preventive Cardiology')
                self.assertIsNotNone(policy.license_code(article.get('licenseUrl')))
                self.assertTrue(article.get('issueDate'))
                self.assertEqual(article.get('contentHash'), content.fingerprint(article))
                if policy.requires_source_document(article):
                    self.assertEqual(article.get('fullTextFormat'), 'source-html')
                    self.assertFalse(article['sections'])
                    self.assertFalse(article['references'])
                    for kind, prefix, suffix in [('sourceXml', 'data/sources/', '.xml'), ('sourceHtml', 'data/fulltext/', '.html')]:
                        relative = article[kind]
                        self.assertEqual(relative, f'{prefix}{pmcid}{suffix}')
                        raw = (ROOT / relative).read_bytes()
                        self.assertTrue(raw)
                        self.assertEqual(hashlib.sha256(raw).hexdigest(), article[kind + 'Sha256'])
                    for media in article.get('sourceMedia', {}).values():
                        self.assertTrue(media['src'].startswith(f'assets/pmc/{pmcid}/'))
                        data = (ROOT / media['src']).read_bytes()
                        self.assertTrue(pmc.valid_image(data))
                        self.assertEqual(hashlib.sha256(data).hexdigest(), media['sha256'])
                else:
                    self.assertTrue(article['sections'])
                for section in article['sections']:
                    for block in section.get('blocks', []):
                        if block.get('type') != 'figure':
                            continue
                        source = block.get('src', '')
                        self.assertTrue(source.startswith('assets/pmc/'), source)
                        if source not in checked:
                            self.assertTrue(pmc.valid_image((ROOT / source).read_bytes()), source)
                            checked.add(source)

    def test_automated_episodes_have_matching_sources_and_transcripts(self):
        podcasts = json.loads((ROOT / 'data/podcasts.json').read_text(encoding='utf-8'))
        summaries = json.loads((ROOT / 'data/summaries.json').read_text(encoding='utf-8'))
        for pmcid, podcast in podcasts.items():
            if not podcast.get('aiGenerated'):
                continue
            with self.subTest(pmcid=pmcid):
                article = json.loads((ROOT / f'data/articles/{pmcid}.json').read_text(encoding='utf-8'))
                self.assertTrue(policy.allows_automated_briefing(article))
                summary = summaries[pmcid]
                # Old versions may remain archived; the UI hides them until regenerated.
                if podcast['sourceHash'] != content.fingerprint(article):
                    continue
                self.assertEqual(summary['sourceHash'], podcast['sourceHash'])
                content.validate_draft(summary, content.generation_source(article))
                transcript = (ROOT / podcast['transcript']).read_text(encoding='utf-8')
                content.validate_narration(summary['script'], transcript)
                if podcast.get('audioStorage') == 'github-release':
                    self.assertTrue(media.safe_release_url(podcast['audio'], 'sxa582/ajpc', 'ajpc-briefings'))
                    self.assertGreater(podcast['releaseAssetId'], 0)
                    self.assertRegex(podcast['audioSha256'], r'^[a-f0-9]{64}$')
                    self.assertGreater(podcast['audioBytes'], 1000)
                else:
                    self.assertTrue((ROOT / podcast['audio']).is_file())

    def test_video_companions_have_indexed_sources_and_verified_release_metadata(self):
        videos = json.loads((ROOT/'data/videos.json').read_text(encoding='utf-8'))['videos']
        self.assertEqual(len({video['pmcid'] for video in videos}),len(videos))
        for video in videos:
            with self.subTest(pmcid=video['pmcid']):
                self.assertTrue((ROOT/f'data/articles/{video["pmcid"]}.json').is_file())
                self.assertRegex(video['sourceHash'], r'^[a-f0-9]{64}$')
                self.assertRegex(video['videoSha256'], r'^[a-f0-9]{64}$')
                self.assertTrue(video['video'].startswith('https://github.com/sxa582/ajpc/releases/download/ajpc-explainers/' + video['pmcid'] + '-'))
                self.assertTrue(video['video'].endswith('.mp4'))
                self.assertGreater(video['releaseAssetId'],0)
                self.assertGreater(video['videoBytes'],1000)
                self.assertGreater(video['durationSeconds'],10)
                self.assertTrue((ROOT/video['poster']).is_file())

    def test_all_release_recordings_have_an_indexed_source_and_verified_asset_metadata(self):
        podcasts = json.loads((ROOT/'data/podcasts.json').read_text(encoding='utf-8'))
        for pmcid, recording in podcasts.items():
            if recording.get('audioStorage') != 'github-release':
                continue
            with self.subTest(pmcid=pmcid):
                article = json.loads((ROOT/f'data/articles/{pmcid}.json').read_text(encoding='utf-8'))
                # Source updates may supersede a recording; the UI hides stale audio.
                self.assertRegex(recording['sourceHash'], r'^[a-f0-9]{64}$')
                self.assertTrue(media.safe_release_url(recording['audio'], 'sxa582/ajpc', 'ajpc-briefings'))
                self.assertRegex(recording['audioSha256'], r'^[a-f0-9]{64}$')
                self.assertGreater(recording['releaseAssetId'], 0)
                self.assertGreater(recording['audioBytes'], 1000)
                self.assertGreater(recording['durationSeconds'], 0)
                self.assertNotIn('alternativeRecordings', recording)


if __name__ == '__main__':
    unittest.main()
