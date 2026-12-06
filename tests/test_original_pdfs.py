import hashlib
import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
pmc = importlib.import_module('import_pmc')


class OriginalPdfTests(unittest.TestCase):
    pdf = b'%PDF-1.7\n' + b'x' * 600 + b'\n%%EOF\n'

    def article(self):
        return {'pmcid': 'PMC1', 'title': 'Source title', 'licenseUrl': 'https://creativecommons.org/licenses/by-nc-nd/4.0/',
                'abstract': [{'text': 'The source abstract.'}], 'sections': [{'blocks': [{'type': 'paragraph', 'text': 'Source body.'}]}],
                'references': [{'text': 'Source reference.'}]}

    def asset(self):
        return {'url': 'https://pmc-oa-opendata.s3.amazonaws.com/PMC1.1/PMC1.1.pdf', 'etag': '"' + hashlib.md5(self.pdf).hexdigest() + '"'}

    def test_keeps_exact_original_pdf_and_publishes_metadata_instead_of_reworked_body(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            article = self.article()
            with patch.object(pmc, 'cloud_assets', return_value={'PMC1.1.pdf': self.asset()}), patch.object(pmc, 'request_bytes', return_value=self.pdf):
                self.assertEqual(pmc.download_original_pdf(article, root, ''), 1)
            self.assertEqual((root / article['originalPdf']).read_bytes(), self.pdf)
            self.assertEqual(article['originalPdfSha256'], hashlib.sha256(self.pdf).hexdigest())
            self.assertEqual(article['abstract'], [{'text': 'The source abstract.'}])
            self.assertEqual(article['sections'], [])
            self.assertEqual(article['references'], [])
            pmc.write_article(article, root)
            with patch.object(pmc, 'cloud_assets', return_value={'PMC1.1.pdf': self.asset()}), patch.object(pmc, 'request_bytes') as request:
                self.assertEqual(pmc.download_original_pdf(article, root, ''), 0)
                request.assert_not_called()

    def test_challenge_html_and_checksum_mismatch_never_replace_original_pdf(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'assets/pmc/PMC1/PMC1.1.pdf'
            path.parent.mkdir(parents=True)
            path.write_bytes(self.pdf)
            for response in (b'<html>challenge</html>', self.pdf.replace(b'x', b'y')):
                with self.subTest(response=response[:15]), patch.object(pmc, 'cloud_assets', return_value={'PMC1.1.pdf': self.asset()}), patch.object(pmc, 'request_bytes', return_value=response):
                    with self.assertRaises(ValueError):
                        pmc.download_original_pdf(self.article(), root, '')
                self.assertEqual(path.read_bytes(), self.pdf)

    def test_unverified_noncommercial_article_cannot_be_written(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                pmc.write_article(self.article(), Path(directory))


if __name__ == '__main__':
    unittest.main()
