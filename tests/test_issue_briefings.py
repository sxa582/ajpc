import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from briefing_content import generation_source, fingerprint
from content_policy import allows_automated_briefing
from run_issue_briefings import active_papers, pending_papers, can_reserve


class IssueBriefingTests(unittest.TestCase):
    def test_active_issue_selection_includes_current_and_forthcoming_and_all_article_types(self):
        index = {'currentVolume':'31', 'forthcomingVolumes':['32','33'], 'articles':[
            {'pmcid':'PMC1','volume':'30','articleType':'Research Article'},
            {'pmcid':'PMC2','volume':'31','articleType':'Brief Report'},
            {'pmcid':'PMC3','volume':'31','articleType':'Review Article'},
            {'pmcid':'PMC4','volume':'32','articleType':'Research Article'},
            {'pmcid':'PMC5','volume':'33','articleType':'Editorial'}]}
        self.assertEqual([entry['pmcid'] for entry in active_papers(index)], ['PMC2','PMC4','PMC3','PMC5'])

    def test_pending_backfill_includes_baselined_papers_and_only_retries_old_reviewer_failures(self):
        index = {'currentVolume':'31','forthcomingVolumes':['32'], 'articles':[
            {'pmcid':f'PMC{i}','volume':'31' if i<4 else '32','contentHash':f'hash{i}','articleType':'Research Article'}
            for i in range(1,6)]}
        podcasts = {'PMC1': {'ownerProvided':True}, 'PMC2': {'aiGenerated':True,'sourceHash':'old'}}
        state = {'seen':{f'PMC{i}':f'hash{i}' for i in range(1,6)},'reservations':[
            {'pmcid':'PMC3','sourceHash':'hash3','status':'failed','usageSettled':True,
             'failureDetail':'Independent source check did not approve the briefing: legacy failure'},
            {'pmcid':'PMC4','sourceHash':'hash4','status':'failed','usageSettled':True,'failureDetail':'Narration failed'}]}
        self.assertEqual(pending_papers(index,podcasts,state), ['PMC2','PMC3','PMC5'])
        state['reservations'].append({'pmcid':'PMC3','sourceHash':'hash3','status':'failed','usageSettled':True,'failureDetail':'New failure'})
        self.assertEqual(pending_papers(index,podcasts,state), ['PMC2','PMC5'])

    def test_complete_verified_xml_is_used_without_changing_fingerprint(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'data/sources/PMC1.xml'
            path.parent.mkdir(parents=True)
            raw = b'<article><front><article-meta><article-id pub-id-type="pmcid">PMC1</article-id><abstract><p>Abstract finding.</p></abstract></article-meta></front><body><sec><title>Results</title><p>The full source finding with <italic>important</italic> limitations.</p><table-wrap><table><tr><td>Table evidence.</td></tr></table></table-wrap></sec></body></article>'
            path.write_bytes(raw)
            article = {'pmcid':'PMC1','title':'Study','sections':[], 'fullTextFormat':'source-html','sourceXml':'data/sources/PMC1.xml','sourceXmlSha256':hashlib.sha256(raw).hexdigest()}
            before = fingerprint(article)
            source = generation_source(article,root)
            self.assertIn('Table evidence.',source['sections'][1]['text'])
            self.assertIn('important limitations.',source['sections'][1]['text'])
            self.assertEqual(fingerprint(article),before)
            path.write_bytes(raw.replace(b'important',b'changed'))
            with self.assertRaisesRegex(ValueError,'checksum'):
                generation_source(article,root)

    def test_permission_override_does_not_cover_other_papers_or_changed_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory);(root/'config').mkdir()
            article = {'pmcid':'PMC1','title':'Study','sections':[], 'licenseUrl':'https://creativecommons.org/licenses/by-nc-nd/4.0/'}
            permissions = {'articles':{'PMC1':{'sourceHash':fingerprint(article),'basis':'owner-instruction'}}}
            (root/'config/briefing-permissions.json').write_text(json.dumps(permissions))
            self.assertTrue(allows_automated_briefing(article,root))
            self.assertFalse(allows_automated_briefing({**article,'title':'Changed'},root))
            self.assertFalse(allows_automated_briefing({**article,'pmcid':'PMC2'},root))
