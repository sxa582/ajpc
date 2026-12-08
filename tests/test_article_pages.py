import importlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

from lxml import html

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
builder = importlib.import_module('build_article_pages')


class ArticlePreviewTests(unittest.TestCase):
    def test_every_indexed_paper_has_source_metadata_before_javascript(self):
        entries = json.loads((ROOT / 'data/articles.json').read_text(encoding='utf-8'))['articles']
        expected = {builder.page_name(entry['pmcid']) for entry in entries}
        self.assertEqual({p.name for p in ROOT.glob('article-PMC*.html')}, expected)
        sitemap = (ROOT / 'sitemap.xml').read_text(encoding='utf-8')
        self.assertNotIn('article.html?pmcid=', sitemap)
        for entry in entries:
            with self.subTest(pmcid=entry['pmcid']):
                article = json.loads((ROOT / 'data/articles' / (entry['pmcid'] + '.json')).read_text(encoding='utf-8'))
                page = html.parse(str(ROOT / builder.page_name(entry['pmcid'])))
                self.assertEqual(page.xpath('//title/text()'), [article['title'] + ' | AJPC'])
                self.assertEqual(page.xpath('//meta[@property="og:title"]/@content'), [article['title']])
                self.assertEqual(page.xpath('//meta[@name="twitter:title"]/@content'), [article['title']])
                self.assertEqual(page.xpath('//meta[@name="citation_title"]/@content'), [article['title']])
                self.assertEqual(page.xpath('//meta[@name="citation_doi"]/@content'), [article['doi']] if article.get('doi') else [])
                pdf = builder.pdf_url(article)
                self.assertTrue(pdf)
                self.assertEqual(page.xpath('//a[@id="pdfLink"]/@href'), [pdf])
                self.assertFalse(page.xpath('//a[@id="pdfLink"]/@hidden'))
                self.assertEqual(page.xpath('//meta[@name="citation_pdf_url"]/@content'), [pdf])
                if article.get('originalPdfUrl'):
                    self.assertEqual(pdf, article['originalPdfUrl'])
                canonical = 'https://sxa582.github.io/ajpc/' + builder.page_name(entry['pmcid'])
                self.assertEqual(page.xpath('//link[@rel="canonical"]/@href'), [canonical])
                self.assertEqual(page.xpath('//meta[@property="og:url"]/@content'), [canonical])
                self.assertEqual(page.xpath('//body/@data-pmcid'), [entry['pmcid']])
                self.assertIn(canonical, sitemap)
                self.assertEqual(page.xpath('//link[@rel="icon"]/@href'), ['assets/favicon.svg'])
                self.assertTrue(page.xpath('//main//h1'))
                self.assertEqual(page.xpath('//main//h1')[0].text_content(), article['title'])
                data = json.loads(page.xpath('//script[@type="application/ld+json"]/text()')[0])
                self.assertEqual(data['@type'], 'ScholarlyArticle')
                self.assertEqual(data['headline'], article['title'])
                self.assertEqual(data.get('datePublished'), article.get('published') or None)
                names = [a.get('display') or ' '.join(filter(None, [a.get('given'),a.get('surname')])) for a in article.get('authors', [])]
                self.assertEqual(page.xpath('//meta[@name="citation_author"]/@content'), [n for n in names if n])

    def test_generation_is_repeatable_and_only_retires_its_own_stale_pages(self):
        entries = json.loads((ROOT / 'data/articles.json').read_text(encoding='utf-8'))['articles'][:3]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'data/articles').mkdir(parents=True)
            (root / 'config').mkdir()
            for path in ('article.html', 'config/site.json'):
                (root / path).write_bytes((ROOT / path).read_bytes())
            for entry in entries:
                name = 'data/articles/' + entry['pmcid'] + '.json'
                (root / name).write_bytes((ROOT / name).read_bytes())
            (root / 'article-PMC9999999999.html').write_text('stale')
            (root / 'unrelated.html').write_text('preserve')
            builder.build(root, entries)
            for entry in entries:
                name = builder.page_name(entry['pmcid'])
                self.assertEqual((root / name).read_text(encoding='utf-8'), (ROOT / name).read_text(encoding='utf-8'))
            self.assertFalse((root / 'article-PMC9999999999.html').exists())
            self.assertEqual((root / 'unrelated.html').read_text(), 'preserve')
            with self.assertRaises(ValueError):
                builder.build(root, [])
            self.assertTrue((root / builder.page_name(entries[0]['pmcid'])).is_file())

    def test_metadata_escapes_source_text_and_keeps_numeric_comparisons(self):
        article = {'pmcid':'PMC1', 'title':'A & B </script><script>alert(1)</script>',
                   'abstract':[{'text':'Risk < 5%; not increased; 95% CI −2–3.'}],
                   'authors':[{'display':'A & B "Author"'}], 'published':'2026-12-08'}
        head, abstract = builder.metadata(article, 'https://example.org/ajpc')
        self.assertEqual(abstract, article['abstract'][0]['text'])
        page = html.fromstring('<html><head>' + head + '</head><body></body></html>')
        self.assertFalse(page.xpath('//script[not(@type="application/ld+json")]'))
        data = json.loads(page.xpath('//script[@type="application/ld+json"]/text()')[0])
        self.assertEqual(data['headline'], article['title'])
        self.assertEqual(data['abstract'], abstract)
        with self.assertRaises(ValueError):
            builder.page_name('../PMC1')


if __name__ == '__main__':
    unittest.main()
