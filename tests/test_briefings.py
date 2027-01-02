import copy
import importlib
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch, Mock, AsyncMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
content = importlib.import_module('briefing_content')
generation = importlib.import_module('generate_briefings')


class ContentTests(unittest.TestCase):
    def article(self):
        return {'pmcid': 'PMC1', 'doi': '10.1/test', 'title': 'A study', 'sections': [{'title': 'Results', 'blocks': [{'type': 'paragraph', 'text': 'The observational study included 100 people and did not establish causation.'}]}]}

    def test_fingerprint_ignores_asset_urls_but_changes_with_scientific_content(self):
        original = self.article()
        modified = copy.deepcopy(original)
        modified['issueDate'] = '2027-01-01'
        modified['sections'][0]['blocks'][0]['assetETag'] = 'new'
        self.assertEqual(content.fingerprint(original), content.fingerprint(modified))
        modified['sections'][0]['blocks'][0]['text'] = 'A different finding.'
        self.assertNotEqual(content.fingerprint(original), content.fingerprint(modified))

    def test_unbacked_claim_is_rejected(self):
        draft = {'summary': 'Summary ' * 60, 'script': content.DISCLOSURE + ' Study ' * 210, 'limitations': 'Observational study',
                 'claims': [{'claim': 'A supported claim', 'sourceSection': 'section-1', 'evidenceQuote': 'Invented evidence that is not present in the actual source text.'}] * 3}
        with self.assertRaises(ValueError):
            content.validate_draft(draft, content.article_source(self.article()))

    def test_exact_plaintext_evidence_keeps_angle_bracket_comparisons(self):
        quote = 'Risk was lower at p<0.001 for scores > 0 compared with scores = 0.'
        source = {'sections':[{'id':'results','text':quote}]}
        draft = {'summary':'Summary ' * 60,'script':content.DISCLOSURE + ' Study ' * 210,'limitations':'Observational data.',
                 'claims':[{'claim':'A comparison','sourceSection':'results','evidenceQuote':quote}] * 3}
        content.validate_draft(draft,source)
        with self.assertRaises(ValueError):
            content.validate_draft({**draft,'claims':[{'claim':'Changed comparison','sourceSection':'results','evidenceQuote':quote.replace('> 0','< 0')}] * 3},source)

    def test_narration_cannot_change_negation_or_numbers(self):
        content.validate_narration('This did not reduce risk by 10%.', 'This did not reduce risk by 10 percent'.replace(' percent', '%'))
        for transcript in ('This did reduce risk by 10%.', 'This did not reduce risk by 20%.'):
            with self.assertRaises(ValueError):
                content.validate_narration('This did not reduce risk by 10%.', transcript)

    def test_narration_cannot_drop_signs_comparators_or_percentages(self):
        for script, transcript in [('Change was -10%.', 'Change was 10%.'), ('Risk was <5%.', 'Risk was >5%.'), ('Risk was 10%.', 'Risk was 10.'), ('Change was minus ten percent.', 'Change was ten percent.')]:
            with self.subTest(script=script), self.assertRaises(ValueError):
                content.validate_narration(script, transcript)

    def test_narration_draft_requires_spoken_numbers_and_comparisons(self):
        draft = {'summary': 'Summary ' * 60, 'script': content.DISCLOSURE + ' Study ' * 210, 'limitations': 'Observational study',
                 'claims': [{'claim': 'An observational study', 'sourceSection': 'section-1', 'evidenceQuote': self.article()['sections'][0]['blocks'][0]['text']}] * 3}
        source = content.article_source(self.article())
        content.validate_draft(draft, source)
        for finding in ('Change was −10%.', 'The threshold was <5.', 'The dose was 5 mg.', 'The dose was ½ tablet.'):
            with self.subTest(finding=finding), self.assertRaisesRegex(ValueError, 'spoken words'):
                content.validate_draft({**draft, 'script': draft['script'] + finding}, source)

    def test_attached_pipeline_format_keeps_attribution_and_disclosure(self):
        article = self.article()
        article['authors'] = [{'display':'Jane Smith'}, {'display':'John Doe'}]
        source = content.generation_source(article)
        intro = content.OPENING + ' ' + content.DISCLOSURE + ' We discuss A study by Jane Smith and colleagues. '
        words = 470 - len(intro.split()) - len(content.CLOSING.split())
        script = intro + 'Evidence ' * words + content.CLOSING
        draft = {'summary':'Summary ' * 60, 'script':script, 'scriptFormat':content.SCRIPT_FORMAT, 'limitations':'Observational data.',
                 'claims':[{'claim':'Source finding', 'sourceSection':'section-1', 'evidenceQuote':article['sections'][0]['blocks'][0]['text']}] * 3}
        content.validate_draft(draft, source)
        for changed in (script.replace('Jane Smith','An invented author'), script.replace(content.DISCLOSURE,''), script.replace(content.CLOSING,'')):
            with self.assertRaises(ValueError): content.validate_draft({**draft,'script':changed},source)
        self.assertEqual(content.fingerprint(article), content.fingerprint({**article,'authors':[{'display':'Another name'}]}))


class GenerationBudgetTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.config = json.loads((ROOT / 'config/podcasts.json').read_text())
        self.config.update(enabled=True, monthlyBudgetUsd=2, pricesReviewedOn=datetime.now(timezone.utc).date().isoformat())
        entries = []
        for number in range(1, 5):
            article = {'pmcid': f'PMC{number}', 'doi': '10.1/test', 'title': 'Study', 'authors': [{'display':'Jane Smith'}], 'licenseUrl': 'https://creativecommons.org/licenses/by/4.0/', 'sections': [{'title': 'Results', 'blocks': [{'type': 'paragraph', 'text': 'A source finding with measured results and stated limitations. ' * 12}]}]}
            path = self.root / f'data/articles/PMC{number}.json'
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(article))
            entries.append({'pmcid': article['pmcid'], 'contentHash': content.fingerprint(article)})
        (self.root / 'data/articles.json').write_text(json.dumps({'articles': entries}))
        self.batch = self.root / 'batch.json'
        check = patch.object(generation, 'verify_publication')
        check.start()
        self.addCleanup(check.stop)

    def test_disabled_configuration_reserves_nothing(self):
        self.config['enabled'] = False
        self.config['pricesReviewedOn'] = '2020-01-01'
        result = generation.prepare(self.root, self.config, self.batch)
        self.assertEqual(result['items'], [])
        self.assertFalse((self.root / generation.STATE_PATH).exists())

    def test_monthly_budget_and_duplicate_prevention(self):
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'offline-test'}):
            first = generation.prepare(self.root, self.config, self.batch)
            second = generation.prepare(self.root, self.config, self.batch)
        self.assertEqual(len(first['items']), 2)
        self.assertEqual(len(second['items']), 0)
        state = json.loads((self.root / generation.STATE_PATH).read_text())
        self.assertEqual(sum(item['reservedUsd'] for item in state['reservations']), 2)

    def test_missing_key_does_not_reserve_budget(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                generation.prepare(self.root, self.config, self.batch)
        self.assertFalse((self.root / generation.STATE_PATH).exists())

    def test_known_token_usage_releases_the_unused_reservation(self):
        self.config['monthlyBudgetUsd'] = 2.05
        with patch.dict(os.environ, {'OPENAI_API_KEY':'offline-test'}):
            generation.prepare(self.root,self.config,self.batch)
            state=json.loads((self.root/generation.STATE_PATH).read_text())
            for item in state['reservations']: item.update(status='published',usageSettled=True,usageUsd=.01)
            (self.root/generation.STATE_PATH).write_text(json.dumps(state))
            self.assertEqual(len(generation.prepare(self.root,self.config,self.batch)['items']),2)

    def test_uncertain_requests_keep_the_entire_budget_hold(self):
        self.config['monthlyBudgetUsd'] = 2.05
        with patch.dict(os.environ, {'OPENAI_API_KEY':'offline-test'}):
            generation.prepare(self.root,self.config,self.batch)
            state=json.loads((self.root/generation.STATE_PATH).read_text())
            for item in state['reservations']: item.update(status='failed',usageSettled=False,usageUsd=0)
            (self.root/generation.STATE_PATH).write_text(json.dumps(state))
            self.assertFalse(generation.prepare(self.root,self.config,self.batch)['items'])

    def test_only_explicit_known_cost_failures_can_be_retried(self):
        with patch.dict(os.environ, {'OPENAI_API_KEY':'offline-test'}):
            generation.prepare(self.root,self.config,self.batch,'PMC1')
            state=json.loads((self.root/generation.STATE_PATH).read_text())
            state['reservations'][0].update(status='failed',usageSettled=True,usageUsd=.01)
            (self.root/generation.STATE_PATH).write_text(json.dumps(state))
            self.assertEqual(len(generation.prepare(self.root,self.config,self.batch,'PMC1')['items']),1)
            self.assertEqual(len(json.loads((self.root/generation.STATE_PATH).read_text())['reservations']),2)
            self.assertFalse(generation.prepare(self.root,self.config,self.batch,'PMC1')['items'])

    def test_legacy_independent_review_rejection_is_retried_once_automatically(self):
        with patch.dict(os.environ, {'OPENAI_API_KEY':'offline-test'}):
            generation.prepare(self.root, self.config, self.batch, 'PMC1')
            state = json.loads((self.root / generation.STATE_PATH).read_text())
            state['reservations'][0].update(status='failed', usageSettled=True, usageUsd=.01,
                failureDetail='Independent source check did not approve the briefing: previously rejected')
            (self.root / generation.STATE_PATH).write_text(json.dumps(state))
            result = generation.prepare(self.root, self.config, self.batch)
            self.assertIn('PMC1', [item['pmcid'] for item in result['items']])
            state = json.loads((self.root / generation.STATE_PATH).read_text())
            next_attempt = next(item for item in state['reservations'] if item['pmcid']=='PMC1' and item['status']=='reserved')
            next_attempt.update(status='failed', usageSettled=True, usageUsd=.01, failureDetail='Narration failed')
            (self.root / generation.STATE_PATH).write_text(json.dumps(state))
            self.assertNotIn('PMC1', [item['pmcid'] for item in generation.prepare(self.root, self.config, self.batch)['items']])

    def test_supplied_podcast_is_never_replaced_by_a_manual_backfill(self):
        (self.root/'data/podcasts.json').write_text(json.dumps({'PMC1':{'audio':'supplied.mp3'}}))
        with patch.dict(os.environ, {'OPENAI_API_KEY':'offline-test'}):
            self.assertFalse(generation.prepare(self.root,self.config,self.batch,'PMC1')['items'])

    def test_owner_approval_targets_exact_stale_supplied_version_only(self):
        prior_hash = 'a' * 64
        path = self.root / 'data/podcasts.json'
        supplied = {'audio':'supplied.mp3','ownerProvided':True,'sourceHash':prior_hash}
        path.write_text(json.dumps({'PMC1':supplied}))
        with patch.dict(os.environ, {'OPENAI_API_KEY':'offline-test'}):
            self.assertFalse(generation.prepare(self.root,self.config,self.batch,'PMC1')['items'])
            self.assertFalse(generation.prepare(self.root,self.config,self.batch,'PMC1','b'*64)['items'])
            with self.assertRaises(ValueError):
                generation.prepare(self.root,self.config,self.batch,'PMC1,PMC2',prior_hash)
            result = generation.prepare(self.root,self.config,self.batch,'PMC1',prior_hash)
            self.assertEqual(len(result['items']),1)
            self.assertEqual(result['items'][0]['replaceStaleSuppliedHash'],prior_hash)
            self.assertEqual(json.loads(path.read_text())['PMC1'],supplied)
        self.assertFalse(generation.stale_supplied_replacement(supplied,prior_hash,prior_hash))
        self.assertFalse(generation.stale_supplied_replacement({'sourceHash':prior_hash},'b'*64,prior_hash))

    def test_abstract_without_full_article_is_not_reserved(self):
        path=self.root/'data/articles/PMC1.json'
        article=json.loads(path.read_text());article['abstract']=[{'text':'An abstract.'}];article['sections']=[]
        path.write_text(json.dumps(article))
        with patch.dict(os.environ, {'OPENAI_API_KEY':'offline-test'}):
            self.assertFalse(generation.prepare(self.root,self.config,self.batch,'PMC1')['items'])

    def test_noncommercial_sources_do_not_reserve_paid_briefings_even_when_selected(self):
        for path in (self.root / 'data/articles').glob('*.json'):
            article = json.loads(path.read_text())
            article['licenseUrl'] = 'https://creativecommons.org/licenses/by-nc-nd/4.0/'
            path.write_text(json.dumps(article))
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'offline-test'}):
            self.assertEqual(generation.prepare(self.root, self.config, self.batch)['items'], [])
            self.assertEqual(generation.prepare(self.root, self.config, self.batch, 'PMC1')['items'], [])
        self.assertEqual(json.loads((self.root / generation.STATE_PATH).read_text())['reservations'], [])

    def test_existing_baseline_is_not_automatically_backfilled(self):
        state = {'seen': {f'PMC{i}': 'existing' for i in range(1, 5)}, 'reservations': []}
        (self.root / generation.STATE_PATH).write_text(json.dumps(state))
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'offline-test'}):
            self.assertEqual(generation.prepare(self.root, self.config, self.batch)['items'], [])
            self.assertEqual(len(generation.prepare(self.root, self.config, self.batch, 'PMC1')['items']), 1)

    def test_baselined_missing_current_and_upcoming_papers_are_queued_but_archive_is_not(self):
        path = self.root / 'data/articles.json'
        index = json.loads(path.read_text())
        index.update(currentVolume='31', forthcomingVolumes=['32','33'])
        for item, volume in zip(index['articles'], ['30','31','32','33']):
            item['volume'] = volume
        path.write_text(json.dumps(index))
        state = {'seen': {item['pmcid']:item['contentHash'] for item in index['articles']}, 'reservations':[]}
        (self.root / generation.STATE_PATH).write_text(json.dumps(state))
        with patch.dict(os.environ, {'OPENAI_API_KEY':'offline-test'}):
            batch = generation.prepare(self.root, self.config, self.batch)
        self.assertEqual([item['pmcid'] for item in batch['items']], ['PMC2','PMC3'])

    def test_explicit_batch_selects_only_requested_papers_within_existing_limits(self):
        with patch.dict(os.environ, {'OPENAI_API_KEY':'offline-test'}):
            batch = generation.prepare(self.root, self.config, self.batch, 'PMC2,PMC4')
        self.assertEqual([item['pmcid'] for item in batch['items']], ['PMC2','PMC4'])

    def test_version_specific_owner_instruction_allows_requested_backfill(self):
        path = self.root/'data/articles/PMC1.json'
        article = json.loads(path.read_text())
        article['licenseUrl'] = 'https://creativecommons.org/licenses/by-nc-nd/4.0/'
        path.write_text(json.dumps(article))
        (self.root/'config').mkdir()
        (self.root/'config/briefing-permissions.json').write_text(json.dumps({'articles':{'PMC1':{'sourceHash':content.fingerprint(article),'basis':'owner-instruction'}}}))
        with patch.dict(os.environ, {'OPENAI_API_KEY':'offline-test'}):
            self.assertEqual(len(generation.prepare(self.root,self.config,self.batch,'PMC1')['items']),1)

    def run_mock_generation(self, fail_metadata=False, changed_license=False, replace_supplied=False, changed_supplied=False):
        self.config['maxEpisodesPerRun'] = 1
        prior_hash = 'a' * 64
        if replace_supplied:
            (self.root / 'supplied.mp3').write_bytes(b'original owner recording')
            (self.root / 'data/podcasts.json').write_text(json.dumps({'PMC1':{'audio':'supplied.mp3','ownerProvided':True,'sourceHash':prior_hash}}))
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'offline-test'}):
            batch = generation.prepare(self.root, self.config, self.batch, 'PMC1' if replace_supplied else None, prior_hash if replace_supplied else None)
        durable = (self.root / generation.STATE_PATH).read_bytes()
        if changed_supplied:
            (self.root / 'data/podcasts.json').write_text(json.dumps({'PMC1':{'audio':'new-supplied.mp3','ownerProvided':True,'sourceHash':'b'*64}}))
        if changed_license:
            path = self.root / f'data/articles/{batch["items"][0]["pmcid"]}.json'
            article = json.loads(path.read_text())
            article['licenseUrl'] = 'https://creativecommons.org/licenses/by-nc-nd/4.0/'
            path.write_text(json.dumps(article))
        script = content.DISCLOSURE + ' Source-backed narration.' * 110
        draft = {'summary': 'Source-backed summary. ' * 60, 'script': script, 'limitations': 'Observational data.', 'claims': []}
        def encode(command, **kwargs):
            Path(command[-1]).write_bytes(b'ID3' + b'\x00' * 1200)
        original_write = generation.write_json
        failed = False
        def write(path, value):
            nonlocal failed
            if fail_metadata and path.name == 'summaries.json' and not failed:
                failed = True
                raise OSError('simulated metadata write failure')
            original_write(path, value)
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'offline-test'}), \
             patch.dict(sys.modules, {'openai': SimpleNamespace(OpenAI=Mock(return_value=object()))}), \
             patch.object(generation.subprocess, 'check_output', side_effect=['head', 'head\trefs/heads/main', durable]), \
             patch.object(generation.subprocess, 'run', side_effect=encode), \
             patch.object(generation, 'create_draft', return_value=draft) as writer, \
             patch.object(generation, 'narrate', return_value=(b'ID3' + b'\x01' * 1200, script, 200)), \
             patch.object(generation, 'write_json', side_effect=write):
            result = generation.generate(self.root, self.config, batch)
            if changed_license or changed_supplied:
                writer.assert_not_called()
        return result, batch['items'][0]

    def test_successful_generation_publishes_versioned_audio_and_transcript(self):
        result, item = self.run_mock_generation()
        self.assertEqual(result, 0)
        podcasts = json.loads((self.root / 'data/podcasts.json').read_text())
        episode = podcasts[item['pmcid']]
        self.assertIn(item['sourceHash'][:16], episode['audio'])
        self.assertTrue((self.root / episode['audio']).exists())
        self.assertTrue((self.root / episode['transcript']).exists())
        self.assertEqual(json.loads((self.root / generation.STATE_PATH).read_text())['reservations'][0]['status'], 'published')
        summary = json.loads((self.root / 'data/summaries.json').read_text())[item['pmcid']]
        self.assertNotIn('independent-source-check', summary['checks'])
        self.assertIn('exact-source-evidence', summary['checks'])

    def test_approved_stale_supplied_replacement_publishes_new_audio_without_deleting_original(self):
        result, item = self.run_mock_generation(replace_supplied=True)
        self.assertEqual(result,0)
        record = json.loads((self.root / 'data/podcasts.json').read_text())['PMC1']
        self.assertTrue(record['aiGenerated'])
        self.assertEqual(record['sourceHash'],item['sourceHash'])
        self.assertEqual((self.root / 'supplied.mp3').read_bytes(),b'original owner recording')

    def test_stale_supplied_replacement_aborts_if_recording_changed_after_reservation(self):
        result, item = self.run_mock_generation(replace_supplied=True,changed_supplied=True)
        self.assertEqual(result,1)
        record = json.loads((self.root / 'data/podcasts.json').read_text())['PMC1']
        self.assertEqual(record['audio'],'new-supplied.mp3')

    def test_failed_metadata_publication_rolls_back_episode_and_new_files(self):
        result, item = self.run_mock_generation(fail_metadata=True)
        self.assertEqual(result, 1)
        self.assertEqual(json.loads((self.root / 'data/podcasts.json').read_text()), {})
        self.assertEqual(list((self.root / 'assets/podcasts').glob('*.mp3')), [])
        self.assertEqual(json.loads((self.root / generation.STATE_PATH).read_text())['reservations'][0]['status'], 'failed')

    def test_rechecks_license_before_any_paid_generation(self):
        result, item = self.run_mock_generation(changed_license=True)
        self.assertEqual(result, 1)
        self.assertFalse((self.root / 'data/podcasts.json').exists())
        self.assertEqual(json.loads((self.root / generation.STATE_PATH).read_text())['reservations'][0]['status'], 'failed')


class UsageTests(unittest.TestCase):
    def test_text_usage_is_priced_and_unreported_requests_are_not_settled(self):
        meter=generation.UsageMeter();meter.begin()
        self.assertTrue(meter.pending)
        meter.record(SimpleNamespace(input_tokens=1000,output_tokens=500))
        self.assertEqual(str(meter.usd),'0.007')
        self.assertFalse(meter.pending)
        with self.assertRaisesRegex(ValueError, 'only one'):
            meter.begin()
        uncertain = generation.UsageMeter()
        uncertain.begin()
        with self.assertRaises(ValueError): uncertain.record(None)
        self.assertTrue(uncertain.pending)

    def test_draft_generation_uses_one_model_request_and_keeps_evidence_validation(self):
        article = ContentTests().article()
        article['authors'] = [{'display': 'Jane Smith'}]
        intro = content.OPENING + ' ' + content.DISCLOSURE + ' We discuss A study by Jane Smith. '
        script = intro + 'Evidence ' * (470 - len(intro.split()) - len(content.CLOSING.split())) + content.CLOSING
        draft = {'summary': 'Summary ' * 60, 'script': script, 'limitations': 'Observational data.',
                 'claims': [{'claim':'Source finding', 'sourceSection':'section-1', 'evidenceQuote':article['sections'][0]['blocks'][0]['text']}] * 3}
        config = json.loads((ROOT / 'config/podcasts.json').read_text())
        client = Mock()
        client.responses.create.return_value = SimpleNamespace(status='completed', output_text=json.dumps(draft),
            usage=SimpleNamespace(input_tokens=1000, output_tokens=500))
        meter = generation.UsageMeter()
        with patch.dict(os.environ, {'RUNNER_TEMP': ''}):
            result = generation.create_draft(client, article, config, meter)
        self.assertEqual(result['script'], script)
        self.assertEqual(meter.requests, 1)
        client.responses.create.assert_called_once()
        draft['claims'][0]['evidenceQuote'] = 'This quote does not exist in the source article.'
        client.responses.create.return_value.output_text = json.dumps(draft)
        with patch.dict(os.environ, {'RUNNER_TEMP': ''}), self.assertRaisesRegex(ValueError, 'exact supporting quote'):
            generation.create_draft(client, article, config, generation.UsageMeter())


class RevisionInputTests(unittest.TestCase):
    def test_prior_candidate_is_bounded_and_tied_to_the_exact_source(self):
        article = {'pmcid':'PMC1','title':'A study','sections':[]}
        draft = {'summary':'A summary.','script':'A prior candidate.','limitations':'A limitation.'}
        context = {'PMC1':{'sourceHash':content.fingerprint(article),'draft':draft}}
        with patch.dict(os.environ, {'REVISION_CONTEXT_JSON':json.dumps(context)}):
            self.assertEqual(generation.revision_draft(article),draft)
            with self.assertRaisesRegex(ValueError,'source version'):
                generation.revision_draft({**article,'title':'A changed study'})
        context['PMC1']['draft']['script'] = 'x' * 11000
        with patch.dict(os.environ, {'REVISION_CONTEXT_JSON':json.dumps(context)}):
            with self.assertRaisesRegex(ValueError,'bound'):
                generation.revision_draft(article)


if __name__ == '__main__':
    unittest.main()
