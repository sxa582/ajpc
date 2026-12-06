from http.client import IncompleteRead
import importlib
import io
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
http = importlib.import_module('ncbi_http')
pmc = importlib.import_module('import_pmc')


class RequestTests(unittest.TestCase):
    def test_retries_rate_limit_and_incomplete_download(self):
        error = urllib.error.HTTPError('https://example.org', 429, 'Throttled', {'Retry-After': '2'}, None)
        with patch.object(http.urllib.request, 'urlopen', side_effect=[error, IncompleteRead(b'partial'), io.BytesIO(b'complete')]) as opener, patch.object(http.time, 'sleep') as sleep:
            self.assertEqual(http.request_bytes(urllib.request.Request('https://example.org')), b'complete')
        self.assertEqual(opener.call_count, 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [2, 2])

    def test_non_retryable_http_error_fails_immediately(self):
        error = urllib.error.HTTPError('https://example.org', 404, 'Missing', {}, None)
        with patch.object(http.urllib.request, 'urlopen', side_effect=error) as opener:
            with self.assertRaises(urllib.error.HTTPError):
                http.request_bytes(urllib.request.Request('https://example.org'))
        self.assertEqual(opener.call_count, 1)

    def test_retries_transient_eutils_bad_request(self):
        url = 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi'
        error = urllib.error.HTTPError(url, 400, 'Bad Request', {}, None)
        with patch.object(http.urllib.request, 'urlopen', side_effect=[error, io.BytesIO(b'available record')]) as opener, patch.object(http.time, 'sleep'):
            self.assertEqual(http.request_bytes(urllib.request.Request(url)), b'available record')
        self.assertEqual(opener.call_count, 2)

    def test_paces_consecutive_eutils_requests(self):
        request = urllib.request.Request('https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi')
        with patch.object(http, '_last_eutils_request', None), patch.object(http.time, 'monotonic', return_value=10), patch.object(http.time, 'sleep') as sleep, patch.object(http.urllib.request, 'urlopen', side_effect=[io.BytesIO(b'a'), io.BytesIO(b'b')]):
            http.request_bytes(request)
            http.request_bytes(request)
            self.assertAlmostEqual(sleep.call_args.args[0], 0.37)


class AssetTests(unittest.TestCase):
    image = b'GIF89a' + b'valid fixture;'

    def article(self):
        return {'pmcid': 'PMC1', 'sections': [{'blocks': [{'type': 'figure', 'src': 'https://pmc.ncbi.nlm.nih.gov/articles/PMC1/bin/gr1.gif'}]}]}

    def test_html_response_never_overwrites_existing_figure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'assets' / 'pmc' / 'PMC1' / 'gr1.gif'
            path.parent.mkdir(parents=True)
            path.write_bytes(self.image)
            with patch.object(pmc, 'cloud_assets', return_value={'gr1.gif': {'url': 'https://example.org/gr1.gif', 'etag': 'new'}}), patch.object(pmc, 'request_bytes', return_value=b'<!doctype html>CAPTCHA'):
                with self.assertRaises(ValueError):
                    pmc.download_assets(self.article(), root, '')
            self.assertEqual(path.read_bytes(), self.image)

    def test_repairs_invalid_file_with_valid_cloud_image(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'assets' / 'pmc' / 'PMC1' / 'gr1.gif'
            path.parent.mkdir(parents=True)
            path.write_bytes(b'<html>challenge</html>')
            article = self.article()
            with patch.object(pmc, 'cloud_assets', return_value={'gr1.gif': {'url': 'https://example.org/gr1.gif', 'etag': 'abc'}}), patch.object(pmc, 'request_bytes', return_value=self.image):
                self.assertEqual(pmc.download_assets(article, root, '', repair_only=True), 1)
            self.assertEqual(path.read_bytes(), self.image)
            self.assertEqual(article['sections'][0]['blocks'][0]['src'], 'assets/pmc/PMC1/gr1.gif')

    def test_unchanged_etag_reuses_valid_local_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'assets' / 'pmc' / 'PMC1' / 'gr1.gif'
            path.parent.mkdir(parents=True)
            path.write_bytes(self.image)
            article = self.article()
            asset = {'url': 'https://example.org/gr1.gif', 'etag': 'abc'}
            article['sections'][0]['blocks'][0].update(sourceUrl=asset['url'], assetETag=asset['etag'])
            with patch.object(pmc, 'cloud_assets', return_value={'gr1.gif': asset}), patch.object(pmc, 'request_bytes') as request:
                self.assertEqual(pmc.download_assets(article, root, ''), 0)
            request.assert_not_called()

    def test_issue_date_is_separate_from_epub_date(self):
        article = ET.fromstring('<article><front><article-meta><pub-date pub-type="epub"><year>2026</year><month>8</month><day>31</day></pub-date><pub-date pub-type="collection"><year>2027</year><month>1</month></pub-date></article-meta></front></article>')
        self.assertEqual(pmc.extract_date(article), '2026-08-31')
        self.assertEqual(pmc.extract_issue_date(article), '2027-01-01')


if __name__ == '__main__':
    unittest.main()
