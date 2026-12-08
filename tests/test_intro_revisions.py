import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from briefing_content import OPENING, CLOSING, DISCLOSURE, LEGACY_DISCLOSURE, SCRIPT_FORMAT, fingerprint
from manage_briefing_media import save, read
import revise_briefing_intros as revision


class IntroRevisionTests(unittest.TestCase):
    def fixture(self,root):
        article={'pmcid':'PMC1','title':'A study','authors':[{'display':'Jane Smith'}],
                 'sections':[{'title':'Results','blocks':[{'type':'paragraph','text':'An exact source finding with measured results and explicit study limitations.'}]}]}
        source_hash=fingerprint(article)
        script=OPENING+' '+LEGACY_DISCLOSURE+' A study by Jane Smith. '+'Evidence '*430+CLOSING
        transcript='data/transcripts/PMC1-checked.txt'
        (root/'data/articles').mkdir(parents=True)
        (root/'data/transcripts').mkdir()
        save(root/'data/articles/PMC1.json',article)
        (root/transcript).write_text(script,encoding='utf-8')
        episode={'aiGenerated':True,'narrationProvider':'kokoro','sourceHash':source_hash,'transcript':transcript,
                 'releaseAssetId':1,'audioSha256':'old','audio':'old-url'}
        draft={'script':script,'scriptFormat':SCRIPT_FORMAT,'summary':'Summary '*60,'sourceHash':source_hash,
               'checks':['independent-source-check'],'transcript':transcript,'limitations':'Study limitations.',
               'claims':[{'claim':'Source finding','sourceSection':'section-1','evidenceQuote':article['sections'][0]['blocks'][0]['text']}] * 3}
        save(root/'data/podcasts.json',{'PMC1':episode,'PMC2':{'ownerProvided':True,'audio':'supplied.mp3'}})
        save(root/'data/summaries.json',{'PMC1':draft})
        return draft

    def test_only_the_exact_introduction_changes(self):
        original=OPENING+' '+LEGACY_DISCLOSURE+' The finding did not establish causation. '+CLOSING
        revised=revision.revised_script(original)
        self.assertIn(DISCLOSURE,revised)
        self.assertNotIn(LEGACY_DISCLOSURE,revised)
        self.assertEqual(original.replace(LEGACY_DISCLOSURE,''),revised.replace(DISCLOSURE,''))
        with self.assertRaises(ValueError):
            revision.revised_script(original+LEGACY_DISCLOSURE)

    def test_narration_replacement_preserves_supplied_audio_and_checked_findings(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); draft=self.fixture(root)
            client=Mock(); client.ensure_release.return_value={'id':1}
            client.upload.return_value={'id':2,'name':'PMC1-auto-plainintro-test.mp3','created_at':'2026-12-07T00:00:00Z',
                'browser_download_url':'https://github.com/sxa582/ajpc/releases/download/ajpc-briefings/PMC1-auto-plainintro-test.mp3'}
            narrator=Mock(side_effect=lambda script:(b'encoded mp3',script,120))
            details={'audioSha256':'a'*64,'durationSeconds':120,'duration':'2:00','audioBytes':3000}
            config={'repository':'sxa582/ajpc','releaseTag':'ajpc-briefings'}
            with patch.object(revision,'audio_details',return_value=details):
                report=revision.revise(root,client,config,narrator)
            self.assertEqual(len(report),1)
            self.assertEqual(read(root/'data/podcasts.json')['PMC2'],{'ownerProvided':True,'audio':'supplied.mp3'})
            updated=read(root/'data/summaries.json')['PMC1']
            self.assertEqual(updated['claims'],draft['claims'])
            self.assertEqual(updated['summary'],draft['summary'])
            self.assertNotIn(LEGACY_DISCLOSURE,(root/updated['transcript']).read_text(encoding='utf-8'))
            self.assertEqual(read(root/'data/podcasts.json')['PMC1']['uploadedAt'],'2026-12-07T00:00:00Z')
            self.assertEqual(revision.revise(root,client,config,narrator),[])
            self.assertEqual(narrator.call_count,1)

    def test_changed_sources_are_rejected_before_any_narration_or_upload(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); self.fixture(root)
            article=read(root/'data/articles/PMC1.json');article['title']='Changed source'
            save(root/'data/articles/PMC1.json',article)
            before=(root/'data/podcasts.json').read_bytes();client=Mock();narrator=Mock()
            with self.assertRaisesRegex(ValueError,'Source changed'):
                revision.revise(root,client,{},narrator)
            narrator.assert_not_called();client.upload.assert_not_called()
            self.assertEqual(before,(root/'data/podcasts.json').read_bytes())
