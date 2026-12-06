import importlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
jobs = importlib.import_module('sync_jobs')


class JobsTests(unittest.TestCase):
    def test_extracts_full_titles_and_metadata_without_description_or_tracking(self):
        source = '''<div class="job-card is-spotlight" data-job-id="78817736"><img src="logo.jpg"/><div class="company-name">Carilion &amp; Clinic</div><div class="job-title" title="Medical Director of Advanced Cardiac Imaging"><button>Medical Director…</button></div><span class="meta-location"><i></i>Roanoke, Virginia</span><p>Full description should not be mirrored</p></div>'''
        result = jobs.parse_jobs(source)
        self.assertEqual(result[0]['title'], 'Medical Director of Advanced Cardiac Imaging')
        self.assertEqual(result[0]['employer'], 'Carilion & Clinic')
        self.assertEqual(result[0]['location'], 'Roanoke, Virginia')
        self.assertEqual(result[0]['url'], 'https://careers.aspconline.org/jobs/?job_id=78817736')
        self.assertNotIn('description', result[0])

    def test_rejects_challenge_or_changed_markup(self):
        with self.assertRaises(ValueError):
            jobs.parse_jobs('<html>Please verify you are human</html>')


if __name__ == '__main__':
    unittest.main()
