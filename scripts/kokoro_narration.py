"""CPU narration adapted from the owner's supplied AJPC briefing pipeline."""
import argparse
import hashlib
import json
import math
import re
from pathlib import Path

from briefing_content import validate_narration

RATE = 24000
MODEL_REPO = 'hexgrad/Kokoro-82M'
MODEL_REVISION = 'f3ff3571791e39611d31c381e3a41a3af07b4987'
MODEL_SHA256 = '496dba118d1a58f5f3db2efc88dbdc216e0483fc89fe6e47ee1f2c53f18ad1e4'
SMOKE_SCRIPT = ('Welcome to AJPC Briefing, from the American Journal of Preventive Cardiology. '
                'This is an automated voice check, not a summary of a research paper. '
                'The narrator should pronounce lipoprotein, cardiovascular prevention, and randomized clinical trial clearly. '
                'Thank you for listening to AJPC Briefing.')


def load_pipeline():
    import torch
    from huggingface_hub import hf_hub_download
    from kokoro import KModel, KPipeline
    torch.set_num_threads(2)
    files = {name: hf_hub_download(MODEL_REPO, name, revision=MODEL_REVISION)
             for name in ('config.json', 'kokoro-v1_0.pth', 'voices/af_heart.pt')}
    if hashlib.sha256(Path(files['kokoro-v1_0.pth']).read_bytes()).hexdigest() != MODEL_SHA256:
        raise ValueError('The Kokoro model checksum differs from its reviewed release')
    model = KModel(repo_id=MODEL_REPO, config=files['config.json'], model=files['kokoro-v1_0.pth'])
    pipeline = KPipeline(lang_code='a', repo_id=MODEL_REPO, model=model, device='cpu')
    pipeline.voices['af_heart'] = torch.load(files['voices/af_heart.pt'], weights_only=True)
    return pipeline


def render_mp3(script, output, voice='af_heart', speed=.95, max_seconds=300, pipeline=None):
    import numpy as np
    import soundfile as sf
    if voice != 'af_heart' or not math.isfinite(speed) or not .8 <= speed <= 1.2 or not 1 <= max_seconds <= 300:
        raise ValueError('Narration settings exceed the reviewed bounds')
    pipeline = pipeline if pipeline is not None else load_pipeline()
    script = '\n'.join(re.sub(r'\s+', ' ', part).strip() for part in re.split(r'\n\s*\n', script.strip()) if part.strip())
    parts, coverage, samples = [], [], 0
    silence = np.zeros(int(RATE * .15), dtype=np.float32)
    for number, (graphemes, _, audio) in enumerate(pipeline(script, voice=voice, speed=speed, split_pattern=r'\n+'), 1):
        if audio is None:
            raise ValueError('Kokoro omitted an audio segment')
        if hasattr(audio, 'detach'):
            audio = audio.detach().cpu().numpy()
        segment = np.asarray(audio, dtype=np.float32).reshape(-1)
        if not segment.size or not np.isfinite(segment).all() or float(np.max(np.abs(segment))) <= 1e-6:
            raise ValueError('Kokoro returned an empty, silent, or invalid segment')
        samples += len(segment) + len(silence)
        if samples > RATE * max_seconds:
            raise ValueError('Narration exceeded its duration limit')
        coverage.append(graphemes)
        parts.extend((segment, silence))
        print(f'Kokoro audio segment {number} complete', flush=True)
    if not parts:
        raise ValueError('Kokoro returned no audio')
    transcript = '\n'.join(coverage)
    validate_narration(script, transcript)
    audio = np.concatenate(parts[:-1])
    duration = len(audio) / RATE
    if duration < len(script.split()) * 60 / 260:
        raise ValueError('Narration is implausibly short for the checked script')
    audio *= .9 / float(np.max(np.abs(audio)))
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix('.tmp.mp3')
    try:
        sf.write(str(temporary), audio, RATE, format='MP3', bitrate_mode='CONSTANT')
        info = sf.info(str(temporary))
        if info.samplerate != RATE or info.channels != 1 or abs(info.duration - duration) > .2:
            raise ValueError('The encoded MP3 does not match the generated narration')
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return {'transcript': transcript, 'durationSeconds': duration, 'voice': voice, 'provider': 'kokoro',
            'modelRevision': MODEL_REVISION, 'audioSha256': hashlib.sha256(output.read_bytes()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--script', type=Path)
    parser.add_argument('--smoke', action='store_true')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--receipt', required=True, type=Path)
    parser.add_argument('--voice', default='af_heart')
    parser.add_argument('--speed', type=float, default=.95)
    parser.add_argument('--max-seconds', type=int, default=300)
    args = parser.parse_args()
    if bool(args.script) == bool(args.smoke):
        parser.error('Choose one script file or a voice smoke test')
    script = SMOKE_SCRIPT if args.smoke else args.script.read_text(encoding='utf-8')
    receipt = render_mp3(script, args.output, args.voice, args.speed, args.max_seconds)
    args.receipt.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in receipt.items() if key != 'transcript'}))


if __name__ == '__main__':
    main()
