import hashlib
import importlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from lxml import etree as E
from lxml import html

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
source = importlib.import_module('import_aspc_abstracts')
builder = importlib.import_module('build_aspc_pages')


class ASPCIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = ROOT / 'data/aspc/2025'
        cls.index = json.loads((cls.folder / 'index.json').read_text(encoding='utf-8'))
        cls.manifest = json.loads((cls.folder / 'manifest.json').read_text(encoding='utf-8'))

    def test_complete_collection_and_native_pages_preserve_imported_text(self):
        self.assertEqual(len(self.index), 175)
        self.assertEqual(len({r['id'] for r in self.index}), 175)
        self.assertEqual(sum(r['type'] == 'Scientific abstract' for r in self.index), 152)
        self.assertEqual(sum(r['type'] == 'Case report' for r in self.index), 23)
        tables = figures = 0
        for item in self.index:
            with self.subTest(abstract=item['id']):
                record = json.loads((self.folder / (item['id'] + '.json')).read_text(encoding='utf-8'))
                self.assertTrue(record['correspondingAuthor'])
                self.assertEqual({k: record[k] for k in item}, item)
                self.assertEqual(hashlib.sha256(record['text'].encode()).hexdigest(), record['sourceTextSha256'])
                page = html.parse(str(ROOT / item['url']))
                body = page.xpath('//*[@class="abstract-body"]')[0]
                self.assertEqual(source.compact(body.text_content()), source.compact(record['text']))
                self.assertEqual(page.xpath('//h1')[0].text_content(), item['title'])
                self.assertFalse(body.xpath('.//script|.//iframe|.//object|.//embed'))
                for element in body.iter():
                    self.assertFalse(any(name.startswith('on') for name in element.attrib))
                tables += len(body.xpath('.//table'))
                figures += len(body.xpath('.//img'))
                for image in body.xpath('.//img'):
                    path = (ROOT / item['url']).parent / image.get('src')
                    self.assertTrue(path.is_file(), path)
        self.assertEqual(tables, 50)
        self.assertEqual(figures, 161)

    def test_embedded_image_bytes_are_unchanged(self):
        for filename, metadata in self.manifest['media'].items():
            with self.subTest(image=filename):
                data = (ROOT / 'assets/aspc/2025' / filename).read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(), metadata['sha256'])
                self.assertTrue(data.startswith(b'\x89PNG\r\n\x1a\n') or data.startswith(b'\xff\xd8\xff'))
                self.assertGreater(metadata['width'], 0)
                self.assertGreater(metadata['height'], 0)

    def test_reader_pages_rebuild_exactly(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'data/aspc/2025').mkdir(parents=True)
            (root / 'templates').mkdir()
            (root / 'config').mkdir()
            for name in ('index.json', *(entry['id'] + '.json' for entry in self.index)):
                (root / 'data/aspc/2025' / name).write_bytes((self.folder / name).read_bytes())
            (root / 'templates/aspc-abstract.html').write_bytes((ROOT / 'templates/aspc-abstract.html').read_bytes())
            (root / 'config/site.json').write_bytes((ROOT / 'config/site.json').read_bytes())
            builder.build(root)
            for entry in self.index:
                self.assertEqual((root / entry['url']).read_text(encoding='utf-8'), (ROOT / entry['url']).read_text(encoding='utf-8'))

    def test_word_conversion_preserves_breaks_superscripts_and_escaped_comparisons(self):
        xml = f'''<w:document xmlns:w="{source.NS['w']}"><w:body><w:p>
        <w:r><w:t>Risk &lt; 5% and not increased; </w:t><w:br/><w:t>P=0.04, 95% CI −2–3; </w:t></w:r>
        <w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>2</w:t></w:r>
        <w:r><w:t>&lt;script&gt;literal&lt;/script&gt;</w:t></w:r></w:p></w:body></w:document>'''
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'test.docx'
            with ZipFile(path, 'w') as zipfile:
                zipfile.writestr('word/document.xml', xml)
                zipfile.writestr('word/_rels/document.xml.rels', '<Relationships/>')
            converter = source.Converter(path)
            paragraph = converter.doc.find('w:body/w:p', source.NS)
            result = converter.paragraph(paragraph)
            parsed = html.fragment_fromstring(result)
            self.assertEqual(source.compact(parsed.text_content()), source.compact(source.visible(paragraph)))
            self.assertIn('<sup>2</sup>', result)
            self.assertIn('<br />', result)
            self.assertFalse(parsed.xpath('.//script'))

    def test_collection_links_and_sitemap_cover_every_abstract(self):
        collection = html.parse(str(ROOT / 'aspc-abstracts.html'))
        links = set(collection.xpath('//a/@href'))
        sitemap = E.parse(str(ROOT / 'sitemap.xml'))
        urls = set(sitemap.xpath('//*[local-name()="loc"]/text()'))
        for entry in self.index:
            self.assertIn(entry['url'], links)
            self.assertIn('https://sxa582.github.io/ajpc/' + entry['url'], urls)
        for path in ROOT.glob('*.html'):
            page = html.parse(str(path))
            self.assertTrue(page.xpath('//nav//a[@href="aspc-abstracts.html"]'), path.name)

    def test_word_numeric_range_list_label_retains_decimal_value(self):
        # This is a real source range, autoformatted by Word as a numbered list.
        matches = []
        for entry in self.index:
            page = html.parse(str(ROOT / entry['url']))
            matches.extend(page.xpath('//li[@data-marker]'))
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].get('data-marker'), '1.0')
        self.assertEqual(matches[0].get('aria-label'), '1.0 to 5.0)*')

    def test_converter_keeps_custom_word_number_labels(self):
        w = source.NS['w']
        document = f'<w:document xmlns:w="{w}"><w:body><w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="10"/></w:numPr></w:pPr><w:r><w:t>to 5.0)*</w:t></w:r></w:p></w:body></w:document>'
        numbering = f'<w:numbering xmlns:w="{w}"><w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1.0"/></w:lvl></w:abstractNum><w:num w:numId="10"><w:abstractNumId w:val="0"/></w:num></w:numbering>'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'range.docx'
            with ZipFile(path, 'w') as archive:
                archive.writestr('word/document.xml', document)
                archive.writestr('word/numbering.xml', numbering)
                archive.writestr('word/_rels/document.xml.rels', '<Relationships/>')
            converter = source.Converter(path)
            result = converter.paragraph(converter.doc.find('w:body/w:p', source.NS))
            self.assertIn('data-marker="1.0"', result)
            self.assertIn('aria-label="1.0 to 5.0)*"', result)


if __name__ == '__main__':
    unittest.main()
