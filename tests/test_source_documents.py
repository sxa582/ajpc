import base64
import hashlib
import io
import importlib
import sys
import tempfile
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
pmc = importlib.import_module('import_pmc')
source = importlib.import_module('source_document')


class SourceDocumentTests(unittest.TestCase):
    xml = b'''<article xmlns:xlink="http://www.w3.org/1999/xlink"><front><journal-meta><journal-title-group><journal-title>AJPC</journal-title></journal-title-group></journal-meta><article-meta><article-id pub-id-type="pmc">PMC1</article-id><title-group><article-title>The source title</article-title></title-group><permissions><copyright-statement>Original copyright notice.</copyright-statement><license xlink:href="https://creativecommons.org/licenses/by-nc-nd/4.0/"><license-p>Original license notice.</license-p></license></permissions><abstract><p>The source abstract.</p></abstract></article-meta></front><body><sec><title>Results</title><p>The complete source finding.</p><fig id="f1"><label>Figure 1</label><caption><p>Original figure legend.</p></caption><graphic xlink:href="gr1.jpg"/><attrib>Original figure credit.</attrib></fig><table-wrap id="t1"><table><tr><td>Original table cell.</td></tr></table><table-wrap-foot><fn id="fn1"><p>Original table footnote.</p></fn></table-wrap-foot></table-wrap></sec></body><back><ack><title>Acknowledgments</title><p>Original acknowledgments.</p></ack><app-group><app id="a1"><title>Appendix</title><p>Original appendix finding.</p></app></app-group><ref-list><ref id="r1"><mixed-citation>Original reference authors and title.</mixed-citation></ref></ref-list></back></article>'''
    assets = {'gr1.jpg': {'url': 'https://pmc-oa-opendata.s3.amazonaws.com/PMC1.1/gr1.jpg'},
              'PMC1.1.pdf': {'url': 'https://pmc-oa-opendata.s3.amazonaws.com/PMC1.1/PMC1.1.pdf'}}

    def article(self):
        return {'pmcid': 'PMC1', 'title': 'The source title', 'licenseUrl': 'https://creativecommons.org/licenses/by-nc-nd/4.0/',
                'abstract': [{'text': 'The source abstract.'}], 'sections': [{'blocks': []}], 'references': []}

    def test_preserves_exact_xml_and_displays_source_notices_figures_footnotes_and_back_matter(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            article = self.article()
            source.preserve_source_document(article, self.xml, self.assets, root)
            self.assertEqual((root / article['sourceXml']).read_bytes(), self.xml)
            self.assertEqual(article['sourceXmlSha256'], hashlib.sha256(self.xml).hexdigest())
            rendered = (root / article['sourceHtml']).read_text(encoding='utf-8')
            for text in ['The complete source finding.', 'Original copyright notice.', 'Original license notice.', 'Original figure credit.',
                         'Original table footnote.', 'Original acknowledgments.', 'Original appendix finding.', 'Original reference authors and title.']:
                self.assertIn(text, rendered)
            self.assertIn(self.assets['gr1.jpg']['url'], rendered)
            self.assertIn("script-src 'none'", rendered)
            pmc.write_article(article, root)
            (root / article['sourceXml']).write_bytes(b'changed')
            with self.assertRaises(ValueError):
                pmc.write_article(article, root)

    def test_external_entities_and_unresolved_figures_fail_before_publication(self):
        with self.assertRaises(ValueError):
            source.render_source(self.xml, {})
        malicious = b'<!DOCTYPE article [<!ENTITY injected SYSTEM "file:///private-secret">]><article><body><p>&injected;</p></body></article>'
        with self.assertRaises(ValueError):
            source.render_source(malicious, {})

    def test_efetch_wrapped_citation_keys_resolve_in_concurrent_transforms(self):
        article = self.xml.replace(b'The complete source finding.', b'The complete source finding.<xref ref-type="bibr" rid="r1">1</xref>')
        wrapped = b'<pmc-articleset>' + article + b'</pmc-articleset>'
        source.transform()
        with ThreadPoolExecutor(max_workers=4) as workers:
            results = list(workers.map(lambda _: source.render_source(wrapped, self.assets), range(8)))
        for rendered in results:
            self.assertIn(b'href="#r1"', rendered)
            self.assertIn(b'Original reference authors and title.', rendered)

    def test_noncommercial_article_without_preserved_source_cannot_be_written(self):
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(ValueError):
            pmc.write_article(self.article(), Path(directory))

    def test_original_private_character_svg_bytes_render_as_inert_images(self):
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="20pt" height="16pt"><path d="M0 0L10 10"/></svg>'
        from lxml import etree
        private = etree.Element('private-char', name='E00C', description='bond, double bond')
        etree.SubElement(private, 'glyph-data', format='SVG').text = svg.decode()
        raw = self.xml.replace(b'The complete source finding.', b'The complete source finding.' + etree.tostring(private))
        rendered = source.render_source(raw, self.assets)
        self.assertIn(b'data:image/svg+xml;base64,' + base64.b64encode(svg), rendered)
        self.assertIn(b'alt="bond, double bond"', rendered)
        self.assertNotIn(b'[Private character', rendered)
        with self.assertRaises(ValueError):
            source.render_source(raw.replace(b'&lt;path ', b'&lt;script '), self.assets)

    def test_missing_equation_graphic_is_preserved_from_original_mirror_and_cached(self):
        raw = self.xml.replace(b'gr1.jpg', b'fx1.gif')
        image = b'GIF89a' + b'original equation image;'
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            archive.writestr('fx1.gif', image)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            article = self.article()
            with patch.object(source, 'request_bytes', return_value=buffer.getvalue()) as request:
                source.preserve_source_document(article, raw, {}, root)
            request.assert_called_once()
            media = article['sourceMedia']['fx1.gif']
            self.assertEqual((root / media['src']).read_bytes(), image)
            self.assertEqual(media['sha256'], hashlib.sha256(image).hexdigest())
            pmc.write_article(article, root)
            with patch.object(source, 'request_bytes') as request:
                source.preserve_source_document(self.article(), raw, {}, root)
                request.assert_not_called()


if __name__ == '__main__':
    unittest.main()
