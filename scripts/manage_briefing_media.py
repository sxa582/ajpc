#!/usr/bin/env python3
"""Upload/migrate recordings, or index new owner uploads from AJPC's audio release."""
import argparse
import json
import os
import re
import subprocess
from pathlib import Path

from briefing_content import fingerprint
from release_media import ReleaseClient, audio_details, release_fields, settings

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def save(path, value):
    temporary = path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def add_recording(catalog, pmcid, recording):
    current = catalog.get(pmcid)
    if current and current.get('audioSha256') == recording['audioSha256'] and current.get('audio') == recording['audio']:
        return False
    catalog[pmcid] = recording
    return True


def owner_recording(root, pmcid, asset, raw, config):
    if config.get('ownerUploadsAuthorized') is not True:
        raise ValueError('Owner uploads are not enabled')
    article = read(root / f'data/articles/{pmcid}.json')
    return {**audio_details(raw), **release_fields(asset, config), 'title':'AJPC Briefing',
            'description':'An owner-supplied audio briefing for this article.', 'ownerProvided':True,
            'permissionBasis':'owner-instruction', 'sourceHash':fingerprint(article), 'available':True,
            'uploadedAt':asset.get('created_at', '')}


def migrate(root, client, config, excluded_ids=()):
    path = root / 'data/podcasts.json'
    catalog = read(path)
    release = client.ensure_release(config)
    count = 0
    for pmcid, episode in catalog.items():
        if pmcid in excluded_ids:
            continue
        for recording in [episode]:
            audio = recording.get('audio', '')
            if audio.startswith('https://'):
                continue
            if not re.fullmatch(r'assets/podcasts/PMC\d+[-A-Za-z0-9_.]*\.mp3', audio):
                raise ValueError('Unexpected local audio path')
            raw = (root / audio).read_bytes()
            details = audio_details(raw)
            asset = client.upload(release, f'{pmcid}-{details["audioSha256"][:16]}.mp3', raw)
            recording.update(details)
            recording.update(release_fields(asset, config))
            recording['sourceHash'] = recording.get('sourceHash') or fingerprint(read(root / f'data/articles/{pmcid}.json'))
            recording['available'] = True
            if not recording.get('aiGenerated'):
                recording['ownerProvided'] = True
            count += 1
            print(json.dumps({'migrated':count, 'pmcid':pmcid}), flush=True)
    save(path, catalog)
    return {'migrated':count, 'release':release['html_url']}


def upload_folder(root, folder, client, config):
    path = root / 'data/podcasts.json'
    catalog = read(path)
    release = client.ensure_release(config)
    index = {entry['pmcid'] for entry in read(root / 'data/articles.json')['articles']}
    candidates = []
    # Validate the complete batch before making any uploads or changing the catalogue.
    for file in sorted(folder.glob('*.mp3')):
        match = re.fullmatch(r'(PMC\d+)(?:[-_][A-Za-z0-9_.-]+)?\.mp3', file.name, re.I)
        if not match or match[1].upper() not in index:
            raise ValueError(f'An indexed PMCID is required in the filename: {file.name}')
        candidates.append((file, match[1].upper(), audio_details(file.read_bytes())))
    if not candidates:
        raise ValueError('No MP3 files found in the supplied folder')
    added = 0
    for number, (file, pmcid, details) in enumerate(candidates, 1):
        raw = file.read_bytes()
        import hashlib
        if hashlib.sha256(raw).hexdigest() != details['audioSha256']:
            raise ValueError('A source recording changed after batch validation')
        asset = client.upload(release, f'{pmcid}-supplied-{details["audioSha256"][:16]}.mp3', raw)
        recording = owner_recording(root, pmcid, asset, raw, config)
        added += add_recording(catalog, pmcid, recording)
        print(json.dumps({'uploaded':number, 'total':len(candidates), 'pmcid':pmcid}), flush=True)
    save(path, catalog)
    return {'files':len(candidates), 'newRecordings':added, 'papers':len(catalog),
            'recordings':len(catalog), 'release':release['html_url']}


def sync(root, client, config):
    path = root / 'data/podcasts.json'
    catalog = read(path)
    release = client.ensure_release(config)
    assets = client.assets(release['id'])
    by_id = {asset['id']:asset for asset in assets if asset.get('state') == 'uploaded'}
    for episode in catalog.values():
        for recording in [episode]:
            asset_id = recording.get('releaseAssetId')
            if not asset_id:
                continue
            asset = by_id.get(asset_id)
            if asset and asset.get('digest') != 'sha256:' + recording.get('audioSha256', ''):
                raise ValueError('A known release asset has unexpected bytes; catalogue preserved')
            recording['available'] = bool(asset)
    index = {entry['pmcid'] for entry in read(root / 'data/articles.json')['articles']}
    added, ignored, newest = 0, [], {}
    for asset in assets:
        if asset.get('state') != 'uploaded':
            continue
        name = asset['name']
        match = re.fullmatch(r'(PMC\d+)(?:[-_][A-Za-z0-9_.-]+)?\.mp3', name, re.I)
        if not match:
            if name.lower().endswith('.mp3'):
                ignored.append({'name':name,'reason':'Filename needs an indexed PMCID'})
            continue
        pmcid = match[1].upper()
        if pmcid not in index or '-auto-' in name:
            ignored.append({'name':name,'reason':'Unknown paper or unregistered generated audio'})
            continue
        key = (asset.get('created_at', ''), asset['id'])
        if pmcid not in newest or key > (newest[pmcid].get('created_at', ''), newest[pmcid]['id']):
            newest[pmcid] = asset
    for pmcid, asset in newest.items():
        current = catalog.get(pmcid, {})
        if current.get('releaseAssetId') == asset['id']:
            continue
        if (current.get('uploadedAt', ''), current.get('releaseAssetId', 0)) > (asset.get('created_at', ''), asset['id']):
            continue
        recording = owner_recording(root, pmcid, asset, client.download(asset), config)
        added += add_recording(catalog, pmcid, recording)
    save(path, catalog)
    return {'newRecordings':added, 'papers':len(catalog), 'recordings':len(catalog), 'ignored':ignored}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['migrate', 'upload-folder', 'sync'])
    parser.add_argument('--folder', type=Path)
    parser.add_argument('--project-root', type=Path, default=ROOT)
    parser.add_argument('--git-credential', action='store_true', help='Use existing local GitHub Git credentials without printing or storing them')
    args = parser.parse_args()
    token = os.environ.get('GITHUB_TOKEN', '')
    if args.git_credential:
        environment = {**os.environ, 'GIT_TERMINAL_PROMPT':'0', 'GCM_INTERACTIVE':'Never'}
        result = subprocess.run(['git','credential','fill'], input='protocol=https\nhost=github.com\n\n',
                                cwd=args.project_root, capture_output=True, text=True, env=environment)
        if result.returncode:
            raise ValueError('Existing GitHub credentials unavailable')
        token = dict(line.split('=',1) for line in result.stdout.splitlines() if '=' in line).get('password','')
    config = settings(args.project_root)
    if config.get('storage') != 'github-release':
        raise ValueError('Configure GitHub Release storage before uploading or indexing audio')
    client = ReleaseClient(config['repository'], token)
    if args.action == 'migrate':
        excluded = {file.stem.upper() for file in args.folder.glob('*.mp3')} if args.folder else set()
        report = migrate(args.project_root, client, config, excluded)
    elif args.action == 'upload-folder':
        if not args.folder or not args.folder.is_dir():
            raise ValueError('Supply the directory containing your MP3s')
        report = upload_folder(args.project_root, args.folder, client, config)
    else:
        report = sync(args.project_root, client, config)
    print(json.dumps(report), flush=True)


if __name__ == '__main__':
    main()
