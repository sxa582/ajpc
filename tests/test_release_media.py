import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import release_media as media
import manage_briefing_media as manage


class ReleaseTests(unittest.TestCase):
    def test_paginates_beyond_first_hundred_assets(self):
        client = media.ReleaseClient('sxa582/ajpc')
        client.request = Mock(side_effect=[[{'id':n} for n in range(100)], [{'id':100}]])
        self.assertEqual(len(client.assets(1)), 101)
        self.assertIn('page=2', client.request.call_args.args[0])

    def test_existing_assets_are_idempotent_and_never_overwritten(self):
        raw = b'recording'
        asset = {'name':'PMC1.mp3', 'state':'uploaded', 'size':len(raw), 'digest':'sha256:' + hashlib.sha256(raw).hexdigest()}
        client = media.ReleaseClient('sxa582/ajpc', 'test-token')
        client.assets = Mock(return_value=[asset])
        self.assertEqual(client.upload({'id':1}, 'PMC1.mp3', raw), asset)
        with self.assertRaises(ValueError):
            client.upload({'id':1}, 'PMC1.mp3', b'changed')

    def test_release_urls_are_confined_to_configured_repository(self):
        base = 'https://github.com/sxa582/ajpc/releases/download/ajpc-briefings/PMC1.mp3'
        self.assertTrue(media.safe_release_url(base, 'sxa582/ajpc', 'ajpc-briefings'))
        for bad in [base + '?x=1', base.replace('github.com', 'evil.example'), base.replace('/PMC1', '/../PMC1'), base.replace('https:', 'http:')]:
            self.assertFalse(media.safe_release_url(bad, 'sxa582/ajpc', 'ajpc-briefings'))

    def test_supplied_recording_replaces_old_audio_and_transcript(self):
        catalog = {'PMC1':{'audio':'old', 'transcript':'old-script', 'aiGenerated':True}}
        new = {'audio':'new', 'audioSha256':'abc', 'ownerProvided':True}
        self.assertTrue(manage.add_recording(catalog, 'PMC1', new))
        self.assertEqual(catalog, {'PMC1':new})
        self.assertFalse(manage.add_recording(catalog, 'PMC1', new))

    def test_silence_and_invalid_files_are_rejected(self):
        import numpy as np
        import soundfile as sf
        stream = io.BytesIO()
        sf.write(stream, np.zeros(24000 * 11), 24000, format='MP3')
        with self.assertRaises(ValueError):
            media.audio_details(stream.getvalue())
        with self.assertRaises(Exception):
            media.audio_details(b'invalid mp3' * 300)

    def test_sync_keeps_newest_preferred_and_ignores_unregistered_generation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'data').mkdir()
            existing = {'audioSha256':'abc', 'releaseAssetId':2, 'uploadedAt':'2026-12-06', 'audio':'new'}
            manage.save(root/'data/podcasts.json', {'PMC1':existing})
            manage.save(root/'data/articles.json', {'articles':[{'pmcid':'PMC1'}]})
            client = Mock()
            client.ensure_release.return_value = {'id':1}
            client.assets.return_value = [
                {'id':1,'name':'PMC1-old.mp3','created_at':'2026-12-01','state':'uploaded','digest':'sha256:old'},
                {'id':2,'name':'PMC1-new.mp3','created_at':'2026-12-06','state':'uploaded','digest':'sha256:abc'},
                {'id':3,'name':'PMC1-auto-unchecked.mp3','created_at':'2026-12-07','state':'uploaded'}]
            report = manage.sync(root, client, {})
            self.assertEqual(report['newRecordings'], 0)
            self.assertEqual(manage.read(root/'data/podcasts.json')['PMC1']['audio'], 'new')
            client.download.assert_not_called()
            client.assets.return_value[1]['digest'] = 'sha256:changed'
            before = (root/'data/podcasts.json').read_bytes()
            with self.assertRaises(ValueError):
                manage.sync(root, client, {})
            self.assertEqual((root/'data/podcasts.json').read_bytes(), before)

    def test_generated_audio_uses_release_storage_when_configured(self):
        config = {'storage':'github-release', 'repository':'sxa582/ajpc', 'releaseTag':'ajpc-briefings'}
        with patch.object(media, 'settings', return_value=config), patch.object(media, 'ReleaseClient') as factory:
            factory.return_value.upload.return_value = {'id':4,'name':'PMC1-auto-test.mp3','browser_download_url':'https://github.com/sxa582/ajpc/releases/download/ajpc-briefings/PMC1-auto-test.mp3'}
            result = media.publish_generated(Path('.'), 'PMC1', 'sourcehash', b'audio')
            self.assertEqual(result['audioStorage'], 'github-release')
            self.assertIn('PMC1-auto-sourcehash-', factory.return_value.upload.call_args.args[1])
