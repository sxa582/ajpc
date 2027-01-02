import hashlib
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from briefing_content import generation_source, fingerprint
from content_policy import allows_automated_briefing, briefing_permission
from run_issue_briefings import active_papers, pending_papers, can_reserve, reservation_slots, process_pending, should_continue, recovery_requests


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

    def test_explicit_recovery_only_consumes_approved_exact_versions_once(self):
        source_hash = 'a'*64
        old_hash = 'b'*64
        failure_id = 'c'*32
        index = {'articles':[{'pmcid':'PMC1','contentHash':source_hash},{'pmcid':'PMC2','contentHash':source_hash}]}
        podcasts = {'PMC1':{'aiGenerated':True,'sourceHash':old_hash},
                    'PMC2':{'ownerProvided':True,'sourceHash':old_hash}}
        state = {'reservations':[{'pmcid':'PMC1','sourceHash':source_hash,'id':failure_id,'status':'failed','usageSettled':True}]}
        config = {'recoveryRequests':{'PMC1':{'sourceHash':source_hash,'expectedFailedReservationIds':[failure_id]},
                                      'PMC2':{'sourceHash':source_hash,'replaceStaleSuppliedHash':old_hash}}}
        self.assertEqual(recovery_requests(index,podcasts,state,config), [('PMC1',''),('PMC2',old_hash)])
        state['reservations'].append({'pmcid':'PMC1','sourceHash':source_hash,'id':'d'*32,'status':'failed','usageSettled':True})
        self.assertEqual(recovery_requests(index,podcasts,state,config), [('PMC2',old_hash)])
        state['reservations'].append({'pmcid':'PMC2','sourceHash':source_hash,'id':'e'*32,'status':'reserved'})
        self.assertFalse(recovery_requests(index,podcasts,state,config))
        state['reservations'].pop()
        index['articles'][1]['contentHash'] = 'f'*64
        self.assertFalse(recovery_requests(index,podcasts,state,config))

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

    def test_standing_authorization_applies_to_future_verified_open_access_ajpc_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); (root/'config').mkdir()
            permissions = {'standingAuthorization': {
                'journal':'American Journal of Preventive Cardiology',
                'basis':'owner-instruction', 'licenseFamilies':['by-nc','by-nc-nd']}}
            (root/'config/briefing-permissions.json').write_text(json.dumps(permissions))
            for family in ('by-nc', 'by-nc-nd'):
                article = {'pmcid':'PMC99999999','journal':'American Journal of Preventive Cardiology',
                           'title':'Future paper','sections':[],
                           'licenseUrl':f'https://creativecommons.org/licenses/{family}/4.0/'}
                self.assertTrue(allows_automated_briefing(article,root))
                self.assertEqual(briefing_permission(article,root),
                                 {'sourceHash':fingerprint(article),'basis':'owner-instruction'})
                updated = {**article,'title':'Updated future paper'}
                self.assertEqual(briefing_permission(updated,root)['sourceHash'],fingerprint(updated))
                self.assertFalse(allows_automated_briefing({**article,'journal':'Other Journal'},root))
                self.assertFalse(allows_automated_briefing({**article,'journal':''},root))
                self.assertFalse(allows_automated_briefing({**article,'pmcid':'unknown'},root))
                self.assertFalse(allows_automated_briefing({**article,'licenseUrl':''},root))
                self.assertFalse(allows_automated_briefing({**article,'licenseUrl':'https://example.com/licenses/by-nc/4.0/'},root))

    def test_backfill_no_longer_stops_at_24_attempts_and_keeps_durable_batches(self):
        config = {'enabled': True, 'monthlyBudgetUsd': 5, 'maxEpisodesPerMonth': 100,
                  'reservationUsdPerEpisode': 1, 'maxEpisodesPerRun': 2}
        pending = [f'PMC{i}' for i in range(1, 30)]
        state = {'reservations': []}
        order = []

        def prepare(root, config, path, selected):
            order.append(('prepare', selected))
            return {'items': selected.split(',')}

        def checkpoint(root, message):
            order.append(('checkpoint', message))

        def generate(root, config, batch):
            order.append(('generate', batch['items']))
            return 0

        with patch('run_issue_briefings.read_json', return_value=state), \
                patch('run_issue_briefings.prepare', side_effect=prepare), \
                patch('run_issue_briefings.checkpoint', side_effect=checkpoint), \
                patch('run_issue_briefings.generate', side_effect=generate), \
                patch('run_issue_briefings.time.monotonic', return_value=0):
            attempted, failures, reason = process_pending(pending, config, 100)
        self.assertEqual((attempted, failures, reason), (29, 0, 'candidates-exhausted'))
        for offset in range(0, len(order), 4):
            self.assertEqual([item[0] for item in order[offset:offset+4]],
                             ['prepare', 'checkpoint', 'generate', 'checkpoint'])
            self.assertLessEqual(len(order[offset+2][1]), 2)

    def test_soft_deadline_only_stops_at_a_checkpoint_and_can_resume(self):
        config = {'enabled': True, 'monthlyBudgetUsd': 5, 'maxEpisodesPerMonth': 100,
                  'reservationUsdPerEpisode': 1, 'maxEpisodesPerRun': 2}
        state = {'reservations': []}
        with patch('run_issue_briefings.read_json', return_value=state), \
                patch('run_issue_briefings.prepare', return_value={'items': ['PMC1', 'PMC2']}) as prepare, \
                patch('run_issue_briefings.checkpoint') as checkpoint, \
                patch('run_issue_briefings.generate', return_value=0), \
                patch('run_issue_briefings.time.monotonic', side_effect=[0, 11]):
            attempted, failures, reason = process_pending(['PMC1', 'PMC2', 'PMC3'], config, 10)
        self.assertEqual((attempted, failures, reason), (2, 0, 'time-limit'))
        self.assertEqual(prepare.call_count, 1)
        self.assertEqual(checkpoint.call_count, 2)
        self.assertTrue(should_continue(reason, attempted, 1, config, state))
        self.assertFalse(should_continue(reason, 0, 1, config, state))
        self.assertFalse(should_continue(reason, attempted, 0, config, state))
        self.assertFalse(should_continue('candidates-exhausted', attempted, 1, config, state))

    def test_budget_and_episode_limits_still_protect_each_batch(self):
        config = {'enabled': True, 'monthlyBudgetUsd': 5, 'maxEpisodesPerMonth': 100,
                  'reservationUsdPerEpisode': 1, 'maxEpisodesPerRun': 2}
        month = datetime.now(timezone.utc).strftime('%Y-%m')
        state = {'reservations': [{'month': month, 'usageSettled': True, 'usageUsd': 3.5}]}
        self.assertEqual(reservation_slots(config, state), 1)
        with patch('run_issue_briefings.read_json', return_value=state), \
                patch('run_issue_briefings.prepare', return_value={'items': ['PMC1']}) as prepare, \
                patch('run_issue_briefings.checkpoint'), \
                patch('run_issue_briefings.generate', return_value=0), \
                patch('run_issue_briefings.time.monotonic', return_value=0):
            process_pending(['PMC1'], config, 10)
        self.assertEqual(prepare.call_args.args[-1], 'PMC1')
        state['reservations'][0]['usageUsd'] = 4.01
        self.assertFalse(can_reserve(config, state))
        with patch('run_issue_briefings.read_json', return_value=state), \
                patch('run_issue_briefings.prepare') as prepare:
            self.assertEqual(process_pending(['PMC2'], config, 10), (0, 0, 'monthly-limit'))
        prepare.assert_not_called()
        self.assertFalse(should_continue('time-limit', 2, 1, config, state))
        state['reservations'][0]['usageUsd'] = 0.03
        self.assertEqual(reservation_slots({**config, 'maxEpisodesPerMonth': 1}, state), 0)
        self.assertFalse(should_continue('time-limit', 2, 1, {**config, 'enabled': False}, state))
