import importlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
pmc = importlib.import_module('import_pmc')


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
                self.assertIn(article['license'], {'CC BY 3.0', 'CC BY 4.0'})
                self.assertTrue(article.get('issueDate'))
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


if __name__ == '__main__':
    unittest.main()
