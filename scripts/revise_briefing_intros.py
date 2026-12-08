"""Re-narrate checked scripts with a shorter introduction, without text API calls."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from briefing_content import DISCLOSURE, LEGACY_DISCLOSURE, OPENING, fingerprint, generation_source, validate_draft, validate_narration
from kokoro_narration import load_pipeline, render_mp3
from manage_briefing_media import read, save
from release_media import ReleaseClient, audio_details, release_fields, settings

ROOT = Path(__file__).resolve().parents[1]
REVISION = 'plain-briefing-intro-v1'


def revised_script(script):
    if not script.startswith(OPENING) or script.count(LEGACY_DISCLOSURE) != 1:
        raise ValueError('Only the exact legacy introduction may be revised')
    revised = script.replace(LEGACY_DISCLOSURE, DISCLOSURE, 1)
    if script.replace(LEGACY_DISCLOSURE, '', 1) != revised.replace(DISCLOSURE, '', 1):
        raise ValueError('Narration content outside the introduction changed')
    return revised


def checkpoint(root):
    subprocess.run([os.sys.executable,'-m','unittest','discover','-s','tests','-p','test_library.py'],cwd=root,check=True)
    subprocess.run(['git','add','data/podcasts.json','data/summaries.json','data/transcripts'],cwd=root,check=True)
    changed = subprocess.run(['git','diff','--cached','--quiet'],cwd=root)
    if changed.returncode == 1:
        subprocess.run(['git','commit','-m','Update briefing introduction and matching transcript'],cwd=root,check=True)
        subprocess.run(['git','push'],cwd=root,check=True)
    elif changed.returncode:
        raise RuntimeError('Unable to inspect the narration checkpoint')


def revise(root, client, config, narrator, commit=False):
    podcasts = read(root/'data/podcasts.json')
    summaries = read(root/'data/summaries.json')
    candidates = []
    # Preflight the whole batch before rendering, uploading, or changing metadata.
    for pmcid, episode in podcasts.items():
        draft = summaries.get(pmcid, {})
        if not episode.get('aiGenerated') or LEGACY_DISCLOSURE not in draft.get('script',''):
            continue
        article = read(root/f'data/articles/{pmcid}.json')
        if episode.get('sourceHash') != fingerprint(article) or draft.get('sourceHash') != episode['sourceHash']:
            raise ValueError('Source changed; the existing narration cannot be revised automatically')
        if 'independent-source-check' not in draft.get('checks',[]) or episode.get('narrationProvider') != 'kokoro':
            raise ValueError('Only checked Kokoro scripts may be re-narrated')
        if not re.fullmatch(r'data/transcripts/PMC\d+[-A-Za-z0-9_.]*\.txt', episode.get('transcript','')):
            raise ValueError('Unexpected transcript path')
        if draft.get('transcript') != episode['transcript']:
            raise ValueError('The summary and recording refer to different transcripts')
        validate_narration(draft['script'], (root/episode['transcript']).read_text(encoding='utf-8'))
        updated = {**draft, 'script':revised_script(draft['script'])}
        validate_draft(updated, generation_source(article,root))
        candidates.append((pmcid,updated))
    print(json.dumps({'pending':len(candidates),'textApiCalls':0}),flush=True)
    if not candidates:
        return []
    release = client.ensure_release(config)
    report = []
    for pmcid, draft in candidates:
        old = podcasts[pmcid]
        raw, transcript, duration = narrator(draft['script'])
        validate_narration(draft['script'],transcript)
        details = audio_details(raw)
        if abs(details['durationSeconds'] - duration) > .25:
            raise ValueError('Encoded narration duration differs from its receipt')
        name = f'{pmcid}-auto-plainintro-{details["audioSha256"][:16]}.mp3'
        asset = client.upload(release,name,raw)
        now = datetime.now(timezone.utc).isoformat()
        podcasts[pmcid] = {**old, **details, **release_fields(asset,config), 'description':'An article briefing grounded in the source paper, with a text transcript.',
                           'introRevision':REVISION, 'narrationRevisedAt':now, 'available':True}
        summaries[pmcid] = {**draft,'introRevision':REVISION,'narrationRevisedAt':now}
        (root/old['transcript']).write_text(transcript+'\n',encoding='utf-8')
        save(root/'data/podcasts.json',podcasts)
        save(root/'data/summaries.json',summaries)
        if commit:
            checkpoint(root)
        report.append({'pmcid':pmcid,'oldAssetId':old.get('releaseAssetId'),'oldSha256':old.get('audioSha256'),
                       'newAssetId':asset['id'],'newSha256':details['audioSha256']})
        print(json.dumps({'revised':len(report),'total':len(candidates),'pmcid':pmcid,'duration':details['duration']}),flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--commit',action='store_true')
    args = parser.parse_args()
    root = ROOT
    voice = read(root/'config/podcasts.json')
    pipeline = None
    def narrator(script):
        nonlocal pipeline
        if pipeline is None:
            pipeline = load_pipeline()
        with tempfile.TemporaryDirectory(prefix='ajpc-intro-') as directory:
            path = Path(directory)/'briefing.mp3'
            receipt = render_mp3(script,path,voice=voice['voice'],speed=voice['voiceSpeed'],max_seconds=voice['maxAudioSeconds'],pipeline=pipeline)
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != receipt['audioSha256']:
                raise ValueError('Narration receipt does not match the encoded MP3')
            return raw, receipt['transcript'], receipt['durationSeconds']
    config = settings(root)
    client = ReleaseClient(config['repository'])
    for key in ('GITHUB_TOKEN','GH_TOKEN','OPENAI_API_KEY'):
        os.environ.pop(key,None)
    report = revise(root,client,config,narrator,args.commit)
    print(json.dumps({'revisedEpisodes':len(report),'textApiCalls':0,'revisions':report}),flush=True)


if __name__ == '__main__':
    main()
