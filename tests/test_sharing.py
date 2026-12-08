import importlib
import json
import sys
import unittest
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from lxml import html
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
sharing=importlib.import_module('share_links')
class SharingTests(unittest.TestCase):
    def test_every_paper_and_congress_abstract_has_static_sharing_links(self):
        paths=[*ROOT.glob('article-PMC*.html'),*(ROOT/'aspc/2025').glob('*.html')]
        papers=json.loads((ROOT/'data/articles.json').read_text(encoding='utf-8'))['articles']
        abstracts=json.loads((ROOT/'data/aspc/2025/index.json').read_text(encoding='utf-8'))
        self.assertEqual(len(paths),len(papers)+len(abstracts))
        for path in paths:
            with self.subTest(page=path.name):
                doc=html.parse(str(path))
                canonical=doc.xpath('//link[@rel="canonical"]/@href')[0]
                panel=doc.xpath('//*[@id="articleShare"]')[0]
                self.assertNotIn('hidden',panel.attrib)
                anchors={a.get('data-share'):a for a in panel.xpath('.//a')}
                self.assertEqual(set(anchors),{'email','x','linkedin'})
                self.assertEqual(parse_qs(urlsplit(anchors['x'].get('href')).query)['url'],[canonical])
                self.assertEqual(parse_qs(urlsplit(anchors['linkedin'].get('href')).query)['url'],[canonical])
                self.assertIn(canonical,parse_qs(urlsplit(anchors['email'].get('href')).query)['body'][0])
                for channel in ('x','linkedin'):
                    self.assertEqual(anchors[channel].get('target'),'_blank')
                    self.assertIn('noopener',anchors[channel].get('rel'))
    def test_composer_urls_escape_titles_and_drop_private_context(self):
        result=sharing.sharing_urls('A & B\r\nBcc: x@example.org','https://example.org/paper?return=private#section')
        mail=parse_qs(urlsplit(result['email']).query)
        self.assertEqual(mail['subject'],['A & B Bcc: x@example.org'])
        self.assertNotIn('bcc',mail)
        self.assertNotIn('private',json.dumps(result))
        with self.assertRaises(ValueError): sharing.sharing_urls('Paper','javascript:alert(1)')
