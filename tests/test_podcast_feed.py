import json
import sys
import unittest
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from build_podcast_feed import eligible, select_new, render_feed, ITUNES, PODCAST, validate_config


def source(i, license='CC BY 4.0'):
    pmcid = f'PMC{i}'
    return {'pmcid':pmcid,'contentHash':'a'*64,'title':f'Research & prevention {i}',
            'authorNames':['Author One','Author Two'], 'volume':'31','published':'2026-12-01',
            'articleType':'Research Article','license':license,'doi':f'10.1000/{i}'}


def recording(i, **changes):
    rec = {'sourceHash':'a'*64,'audioSha256':'b'*64,'available':True,'audioBytes':12345,
           'durationSeconds':180.3,'audioStorage':'github-release','releaseAssetId':i,
           'audio':f'https://github.com/sxa582/ajpc/releases/download/ajpc-briefings/PMC{i}-verified.mp3',
           'aiGenerated':True,'transcript':f'data/transcripts/PMC{i}-verified.txt','description':'Details'}
    rec.update(changes)
    return rec


def config():
    return {'title':'AJPC Briefing','publisher':'American Journal of Preventive Cardiology',
            'description':'Science & prevention', 'language':'en-us','ownerEmail':'podcast@example.org',
            'launchCount':12,'launchEpisodeIds':['PMC2','PMC1'],'releaseWeekdays':[0,1,3,5]}


class PodcastFeedTests(unittest.TestCase):
    def setUp(self):
        self.index = {'currentVolume':'31','articles':[source(i) for i in range(1,20)]}
        self.recordings = {f'PMC{i}':recording(i) for i in range(1,20)}
        self.cfg = config()
        self.state = {'published':{},'lastReleaseDay':None}
        self.now = datetime(2027,1,1,18,0,tzinfo=timezone.utc) # Friday

    def release(self, now=None, verify=lambda rec:True):
        return select_new(self.index,self.recordings,self.state,self.cfg,now or self.now,verify)

    def test_launch_is_durable_and_releases_on_four_configured_days(self):
        selected = self.release()
        self.assertEqual(len(selected),12)
        self.assertEqual(selected[:2],['PMC2','PMC1'])
        frozen = deepcopy(self.state)
        self.assertEqual(self.release(),[])
        self.assertEqual(self.state,frozen)
        self.assertEqual(len(self.release(datetime(2027,1,2,18,tzinfo=timezone.utc))),1) # Saturday
        self.assertEqual(self.release(datetime(2027,1,2,20,tzinfo=timezone.utc)),[])
        self.assertEqual(self.release(datetime(2027,1,3,18,tzinfo=timezone.utc)),[]) # Sunday
        self.assertEqual(len(self.release(datetime(2027,1,4,18,tzinfo=timezone.utc))),1) # Monday
        self.assertEqual(len(self.release(datetime(2027,1,5,18,tzinfo=timezone.utc))),1) # Tuesday
        self.assertEqual(self.release(datetime(2027,1,6,18,tzinfo=timezone.utc)),[]) # Wednesday
        self.assertEqual(len(self.release(datetime(2027,1,7,18,tzinfo=timezone.utc))),1) # Thursday
        for pmcid,entry in frozen['published'].items():
            self.assertEqual(self.state['published'][pmcid],entry)

    def test_immediate_mode_releases_entire_archive_and_same_day_additions(self):
        self.release()
        frozen = deepcopy(self.state)
        self.cfg['releaseMode'] = 'immediate'
        self.assertEqual(len(self.release()), 7)  # Same day as the prior launch
        self.assertEqual(len(self.state['published']), 19)
        for pmcid, entry in frozen['published'].items():
            self.assertEqual(self.state['published'][pmcid], entry)
        self.assertEqual(self.release(), [])
        self.index['articles'].append(source(20))
        self.recordings['PMC20'] = recording(20)
        self.assertEqual(self.release(), ['PMC20'])  # No once-per-day gate
        self.index['articles'].append(source(21))
        self.recordings['PMC21'] = recording(21)
        self.assertEqual(self.release(datetime(2027,1,3,18,tzinfo=timezone.utc)), ['PMC21'])  # Sunday
        self.assertEqual(len({entry['episode'] for entry in self.state['published'].values()}), 21)

    def test_immediate_mode_validates_every_candidate_and_retries_failed_streams(self):
        self.cfg['releaseMode'] = 'immediate'
        # Include a backlog larger than the old cap, a stale record, and a failed stream.
        self.index['articles'].extend(source(i) for i in range(20, 61))
        self.recordings.update({f'PMC{i}': recording(i) for i in range(20, 61)})
        self.recordings['PMC3']['sourceHash'] = 'c'*64
        selected = self.release(verify=lambda rec: rec['releaseAssetId'] != 4)
        self.assertEqual(len(selected), 58)
        self.assertNotIn('PMC3', self.state['published'])
        self.assertNotIn('PMC4', self.state['published'])
        self.assertEqual(self.release(), ['PMC4'])
        root = ET.fromstring(render_feed('https://ajpcardio.com',self.cfg,self.index,self.recordings,self.state))
        items = root.findall('./channel/item')
        self.assertEqual(len(items), 59)
        self.assertEqual(len({i.findtext('guid') for i in items}), 59)
        self.assertEqual(len({i.find('enclosure').get('url') for i in items}), 59)

    def test_invalid_publication_mode_is_rejected(self):
        self.cfg['releaseMode'] = 'unknown'
        with self.assertRaisesRegex(ValueError, 'publication mode'):
            validate_config(self.cfg)

    def test_feed_has_valid_xml_episode_metadata_and_unique_enclosures(self):
        self.release()
        raw = render_feed('https://ajpcardio.com',self.cfg,self.index,self.recordings,self.state)
        root = ET.fromstring(raw)
        items = root.findall('./channel/item')
        self.assertEqual(len(items),12)
        self.assertEqual(root.findtext('./channel/title'),'AJPC Briefing')
        self.assertEqual(root.find('./channel/{'+ITUNES+'}image').get('href'),'https://ajpcardio.com/assets/podcast-cover-2027.jpg')
        self.assertEqual(root.findtext('./channel/image/url'),'https://ajpcardio.com/assets/podcast-cover-2027.jpg')
        self.assertEqual(root.findtext('./channel/{'+ITUNES+'}owner/{'+ITUNES+'}email'),'podcast@example.org')
        self.assertEqual(len({i.findtext('guid') for i in items}),12)
        self.assertEqual(len({i.find('enclosure').get('url') for i in items}),12)
        self.assertEqual(items[0].findtext('guid'),'urn:ajpc:briefing:PMC2')
        self.assertEqual(items[0].findtext('title'),'Research & prevention 2')
        self.assertEqual(items[0].find('enclosure').get('length'),'12345')
        self.assertEqual(items[0].find('enclosure').get('type'),'audio/mpeg')
        self.assertIn('Original article authors',items[0].findtext('description'))
        self.assertIn('AI-assisted',items[0].findtext('description'))
        self.assertIsNotNone(items[0].find('{'+PODCAST+'}transcript'))

    def test_stale_or_unavailable_media_disappears_without_releasing_again(self):
        self.release()
        before = deepcopy(self.state)
        self.recordings['PMC2']['available'] = False
        self.recordings['PMC1']['sourceHash'] = 'c'*64
        rendered = ET.fromstring(render_feed('https://ajpcardio.com',self.cfg,self.index,self.recordings,self.state))
        self.assertEqual(len(rendered.findall('./channel/item')),10)
        self.assertEqual(self.state,before)
        self.assertNotIn('PMC2',self.release(datetime(2027,1,2,18,tzinfo=timezone.utc)))

    def test_policy_and_audio_validation(self):
        self.assertTrue(eligible(source(2),recording(2)))
        self.assertFalse(eligible(source(2,'CC BY-NC-ND 4.0'),recording(2)))
        self.assertTrue(eligible(source(2,'CC BY-NC-ND 4.0'),recording(2,permissionBasis='owner-instruction')))
        self.assertFalse(eligible(source(2,'unknown'),recording(2,permissionBasis='owner-instruction')))
        self.assertFalse(eligible(source(2),recording(2,audio='https://other.example/audio.mp3')))
        self.assertFalse(eligible(source(2),recording(3)))
        self.assertFalse(eligible(source(2),recording(2,audioBytes=0)))

    def test_failed_launch_streaming_preflight_does_not_change_ledger(self):
        with self.assertRaisesRegex(RuntimeError,'streaming-validated'):
            self.release(verify=lambda rec:False)
        self.assertEqual(self.state,{'published':{},'lastReleaseDay':None})

    def test_verification_address_required(self):
        self.cfg['ownerEmail']=''
        with self.assertRaisesRegex(ValueError,'verification email'):
            validate_config(self.cfg)

if __name__ == '__main__':
    unittest.main()
