import importlib
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
narration=importlib.import_module('kokoro_narration')


class KokoroNarrationTests(unittest.TestCase):
    def render(self,script,segments,**kwargs):
        directory=tempfile.TemporaryDirectory();self.addCleanup(directory.cleanup)
        path=Path(directory.name)/'episode.mp3'
        receipt=narration.render_mp3(script,path,pipeline=lambda *a,**k:iter(segments),**kwargs)
        return path,receipt

    def test_complete_script_becomes_a_valid_direct_mp3(self):
        script='The finding did not establish causation.'
        signal=np.sin(np.arange(24000*3)*.1).astype('float32')*.2
        path,receipt=self.render(script,[(script,'phonemes',signal)])
        self.assertEqual(receipt['transcript'],script)
        self.assertEqual(receipt['durationSeconds'],3)
        self.assertEqual(sf.info(str(path)).samplerate,24000)
        self.assertFalse(list(path.parent.glob('*.wav')))
        self.assertFalse(list(path.parent.glob('*.tmp.mp3')))

    def test_missing_negation_silence_and_invalid_samples_are_rejected(self):
        script='The finding did not establish causation.'
        for text,signal in [('The finding did establish causation.',np.ones(72000)),(script,np.zeros(72000)),(script,np.full(72000,np.nan)),(script,None)]:
            with self.subTest(text=text),self.assertRaises(ValueError):self.render(script,[(text,'phonemes',signal)])

    def test_duration_limit_and_empty_results_fail_before_publication(self):
        with self.assertRaises(ValueError):self.render('Source words.',[])
        with self.assertRaises(ValueError):self.render('Source words.',[('Source words.','p',np.ones(72000))],max_seconds=1)
