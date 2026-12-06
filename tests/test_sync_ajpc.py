import contextlib
import importlib
import io
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
sync = importlib.import_module('sync_ajpc')


class SearchTests(unittest.TestCase):
    def test_reads_beyond_1000_results(self):
        ids = [str(i) for i in range(1, 1002)]
        pages = [json.dumps({'esearchresult': {'count': '1001', 'idlist': ids[i:i + 500]}}).encode()
                 for i in (0, 500, 1000)]
        with patch.object(sync, 'request_bytes', side_effect=pages) as request:
            result = sync.fetch_pmcids('audit@example.invalid', None)
        self.assertEqual(len(result), 1001)
        self.assertEqual(result[-1], 'PMC1001')
        self.assertIn('retstart=1000', request.call_args.args[0].full_url)

    def test_rejects_truncated_search_and_duplicate_pages(self):
        for second in ([], ['1']):
            pages = [json.dumps({'esearchresult': {'count': '2', 'idlist': page}}).encode() for page in (['1'], second)]
            with self.subTest(second=second), patch.object(sync, 'request_bytes', side_effect=pages):
                with self.assertRaises(RuntimeError):
                    sync.fetch_pmcids('audit@example.invalid', None)


class IssueTests(unittest.TestCase):
    def test_future_collection_is_not_current_and_switches_on_issue_date(self):
        entries = [{'pmcid': 'PMC1', 'volume': '30', 'issueDate': '2026-12-01'},
                   {'pmcid': 'PMC2', 'volume': '31', 'issueDate': '2027-01-01'}]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = sync.write_index(entries, root, date(2026, 12, 5))
            payload = json.loads(path.read_text())
            self.assertEqual(payload['currentVolume'], '30')
            self.assertEqual(payload['forthcomingVolumes'], ['31'])
            sync.write_index(entries, root, date(2027, 1, 1))
            self.assertEqual(json.loads(path.read_text())['currentVolume'], '31')

    def test_unknown_dates_do_not_guess_a_current_issue(self):
        with tempfile.TemporaryDirectory() as directory:
            path = sync.write_index([{'pmcid': 'PMC1', 'volume': '31'}], Path(directory), date(2026, 12, 5))
            self.assertEqual(json.loads(path.read_text())['currentVolume'], '')


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.path = self.root / 'data' / 'articles.json'
        self.path.parent.mkdir()
        self.old = {'articles': [{'pmcid': 'PMC1', 'title': 'Existing A'}, {'pmcid': 'PMC2', 'title': 'Existing B'}]}
        self.path.write_text(json.dumps(self.old))
        self.original = self.path.read_bytes()
        self.report = self.root / 'report.json'

    def run_sync(self, ids, failing=(), selected=False, exception=RuntimeError, noncommercial=False):
        def fetch(pmcid, *args):
            if pmcid in failing:
                raise exception('simulated failure')
            return pmcid
        def parse(value, pmcid):
            return {'pmcid': pmcid, 'title': 'Fresh ' + pmcid, 'journal': 'American Journal of Preventive Cardiology',
                    'licenseUrl': 'https://creativecommons.org/licenses/by-nc-nd/4.0/' if noncommercial else 'https://creativecommons.org/licenses/by/4.0/',
                    'volume': '30', 'issueDate': '2026-12-01', 'sections': [{'blocks': [{'type': 'paragraph', 'text': 'Body text'}]}]}
        argv = ['sync', '--email', 'audit@example.invalid', '--project-root', str(self.root), '--report', str(self.report), '--keep-going']
        if selected:
            argv += ['--pmcid', ids[0]]
        with patch.object(sys, 'argv', argv), patch.object(sync, 'fetch_pmcids', return_value=ids), \
                patch.object(sync, 'fetch_xml', side_effect=fetch), patch.object(sync, 'parse_article', side_effect=parse), \
                patch.object(sync, 'enrich_reference_authors'), patch.object(sync, 'cloud_assets', return_value={}), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return sync.main()

    def test_partial_failure_preserves_index_and_article_files(self):
        article_dir = self.root / 'data' / 'articles'
        article_dir.mkdir()
        original_article = article_dir / 'PMC1.json'
        original_article.write_text('{"original": true}')
        self.assertEqual(self.run_sync(['PMC1', 'PMC2'], {'PMC2'}), 1)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(original_article.read_text(), '{"original": true}')
        self.assertEqual(json.loads(self.report.read_text())['status'], 'failed')

    def test_background_source_failure_preserves_the_published_batch(self):
        with patch.object(sync, 'prepare_source_article', side_effect=ValueError('Source graphic unavailable')):
            self.assertEqual(self.run_sync(['PMC1', 'PMC2'], noncommercial=True), 1)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(len(json.loads(self.report.read_text())['failures']), 2)

    def test_empty_search_preserves_index(self):
        self.assertEqual(self.run_sync([]), 1)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_selected_refresh_retains_other_articles(self):
        self.assertEqual(self.run_sync(['PMC1'], selected=True), 0)
        self.assertEqual({x['pmcid'] for x in json.loads(self.path.read_text())['articles']}, {'PMC1', 'PMC2'})

    def test_filesystem_permission_error_is_not_a_license_skip(self):
        self.assertEqual(self.run_sync(['PMC1', 'PMC2'], {'PMC2'}, exception=PermissionError), 1)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_confirmed_license_rejection_removes_stale_article(self):
        article_dir = self.root / 'data' / 'articles'
        article_dir.mkdir()
        rejected = article_dir / 'PMC2.json'
        rejected.write_text('{}')
        self.assertEqual(self.run_sync(['PMC1', 'PMC2'], {'PMC2'}, exception=sync.LicenseRejected), 0)
        self.assertEqual([x['pmcid'] for x in json.loads(self.path.read_text())['articles']], ['PMC1'])
        self.assertFalse(rejected.exists())


if __name__ == '__main__':
    unittest.main()
