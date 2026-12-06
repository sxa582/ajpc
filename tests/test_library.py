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


class LibraryIntegrityTests(unittest.TestCase):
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
                if policy.requires_original_pdf(article):
                    self.assertEqual(article.get('fullTextFormat'), 'original-pdf')
                    self.assertFalse(article['sections'])
                    self.assertFalse(article['references'])
                    source = article['originalPdf']
                    self.assertTrue(source.startswith(f'assets/pmc/{pmcid}/'))
                    pdf = (ROOT / source).read_bytes()
                    self.assertTrue(pmc.valid_pdf(pdf), source)
                    self.assertEqual(hashlib.sha256(pdf).hexdigest(), article['originalPdfSha256'])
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
                content.validate_draft(summary, content.article_source(article))
                transcript = (ROOT / podcast['transcript']).read_text(encoding='utf-8')
                content.validate_narration(summary['script'], transcript)
                self.assertTrue((ROOT / podcast['audio']).is_file())


if __name__ == '__main__':
    unittest.main()
