"""Versioned GitHub Release audio, without adding MP3s to the Pages repository."""
import hashlib
import io
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MAX_AUDIO_BYTES = 100 * 1024 * 1024
CDN_HOSTS = {'release-assets.githubusercontent.com', 'objects.githubusercontent.com'}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def settings(root):
    path = Path(root) / 'config/briefing-media.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'storage':'local'}


def audio_details(raw):
    import numpy as np
    import soundfile as sf
    if not 1000 < len(raw) <= MAX_AUDIO_BYTES:
        raise ValueError('MP3 size is outside the supported bounds')
    with sf.SoundFile(io.BytesIO(raw)) as audio:
        duration = len(audio) / audio.samplerate
        if audio.format != 'MP3' or not 10 <= duration <= 1800 or audio.channels not in (1, 2) or not 8000 <= audio.samplerate <= 96000:
            raise ValueError('The file is not a supported playable MP3 briefing')
        if len(audio) * audio.channels > 40_000_000:
            raise ValueError('Decoded audio exceeds the reviewed memory bound')
        # One sequential read avoids libsndfile MP3 seek/reservoir resets.
        block = audio.read(dtype='float32')
        if not np.isfinite(block).all() or len(block) != len(audio):
            raise ValueError('MP3 contains invalid or incomplete decoded audio samples')
        peak = float(np.max(np.abs(block)))
        if peak < 1e-6:
            raise ValueError('MP3 contains only silence')
    seconds = round(duration)
    return {'audioSha256':hashlib.sha256(raw).hexdigest(), 'durationSeconds':round(duration, 3),
            'duration':f'{seconds // 60}:{seconds % 60:02d}', 'audioBytes':len(raw)}


def safe_release_url(url, repository, tag):
    parsed = urllib.parse.urlsplit(url)
    prefix = f'/{repository}/releases/download/{tag}/'
    return (parsed.scheme == 'https' and parsed.netloc == 'github.com' and not parsed.query and not parsed.fragment
            and parsed.path.startswith(prefix) and bool(re.fullmatch(r'PMC\d+[-A-Za-z0-9_.]*\.mp3', parsed.path[len(prefix):], re.I)))


class ReleaseClient:
    def __init__(self, repository, token=None):
        if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repository):
            raise ValueError('Invalid GitHub repository')
        self.repository = repository
        self.token = token if token is not None else os.environ.get('GITHUB_TOKEN', '')
        self.base = f'https://api.github.com/repos/{repository}'
        self.opener = urllib.request.build_opener(NoRedirect)
        self._asset_cache = {}

    def request(self, path, method='GET', data=None, raw=None):
        if not path.startswith('/') or '..' in path or '?' in path.split('/')[1]:
            raise ValueError('Invalid repository API path')
        url = self.base + path
        headers = {'Accept':'application/vnd.github+json', 'User-Agent':'AJPC-Briefings'}
        if self.token:
            headers['Authorization'] = 'Bearer ' + self.token
        if data is not None:
            raw = json.dumps(data).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        with self.opener.open(urllib.request.Request(url, data=raw, headers=headers, method=method), timeout=90) as response:
            return json.load(response)

    def release(self, tag):
        return self.request('/releases/tags/' + urllib.parse.quote(tag, safe=''))

    def ensure_release(self, config):
        try:
            value = self.release(config['releaseTag'])
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
            if not self.token:
                raise ValueError('GitHub authentication is required to create the audio release')
            value = self.request('/releases', 'POST', {'tag_name':config['releaseTag'], 'target_commitish':'main',
                'name':config['releaseName'], 'draft':False, 'prerelease':False, 'make_latest':'false',
                'body':config.get('description', 'MP3 assets for AJPC article briefings. Upload individual files named PMC12345678.mp3 (or PMC12345678-description.mp3). The website matches the PMCID to the article. New owner uploads are indexed by the Sync briefing release workflow and become the preferred recording for that paper. Source articles retain their original copyright and license. Audio is educational and is not personal medical advice.')})
        if value.get('draft') or value.get('tag_name') != config['releaseTag']:
            raise ValueError('Audio release must be published under the configured tag')
        return value

    def assets(self, release_id):
        values = []
        page = 1
        while True:
            batch = self.request(f'/releases/{int(release_id)}/assets?per_page=100&page={page}')
            values.extend(batch)
            if len(batch) < 100:
                return values
            page += 1

    def upload(self, release, name, raw, content_type='audio/mpeg'):
        if content_type not in {'audio/mpeg', 'video/mp4'}:
            raise ValueError('Unsupported release media type')
        if not self.token:
            raise ValueError('GitHub authentication is required to upload audio')
        expected = hashlib.sha256(raw).hexdigest()
        if release['id'] not in self._asset_cache:
            self._asset_cache[release['id']] = self.assets(release['id'])
        for asset in self._asset_cache[release['id']]:
            if asset['name'] == name:
                if asset.get('state') == 'uploaded' and asset.get('digest') == 'sha256:' + expected and asset['size'] == len(raw):
                    return asset
                raise ValueError('An existing release asset has the same name but different or unverified bytes; nothing was overwritten')
        prefix = f'https://uploads.github.com/repos/{self.repository}/releases/{release["id"]}/assets'
        upload_url = release['upload_url'].split('{')[0]
        if upload_url != prefix:
            raise ValueError('Unexpected release upload host or repository')
        url = upload_url + '?' + urllib.parse.urlencode({'name':name})
        request = urllib.request.Request(url, data=raw, method='POST', headers={
            'Authorization':'Bearer ' + self.token, 'Accept':'application/vnd.github+json',
            'Content-Type':content_type, 'User-Agent':'AJPC-Briefings'})
        with self.opener.open(request, timeout=180) as response:
            asset = json.load(response)
        if asset.get('state') != 'uploaded' or asset.get('digest') != 'sha256:' + expected or asset['size'] != len(raw):
            raise ValueError('GitHub did not confirm the expected uploaded audio checksum and size')
        self._asset_cache[release['id']].append(asset)
        return asset

    def download(self, asset):
        if not 1000 < asset.get('size', 0) <= MAX_AUDIO_BYTES:
            raise ValueError('Release asset size is outside the reviewed bounds')
        headers = {'Accept':'application/octet-stream', 'User-Agent':'AJPC-Briefings'}
        if self.token:
            headers['Authorization'] = 'Bearer ' + self.token
        request = urllib.request.Request(self.base + f'/releases/assets/{int(asset["id"])}', headers=headers)
        try:
            response = self.opener.open(request, timeout=90)
        except urllib.error.HTTPError as error:
            if error.code != 302:
                raise
            location = error.headers.get('Location', '')
            target = urllib.parse.urlsplit(location)
            if target.scheme != 'https' or target.hostname not in CDN_HOSTS:
                raise ValueError('Unexpected release asset download host')
            # Never forward GitHub credentials to the signed CDN URL.
            response = urllib.request.urlopen(location, timeout=90)
        with response:
            raw = response.read(MAX_AUDIO_BYTES + 1)
        if len(raw) != asset['size'] or len(raw) > MAX_AUDIO_BYTES:
            raise ValueError('Downloaded audio size differs from its release metadata')
        if asset.get('digest') and asset['digest'] != 'sha256:' + hashlib.sha256(raw).hexdigest():
            raise ValueError('Downloaded audio checksum differs from its release metadata')
        return raw


def release_fields(asset, config):
    url = asset['browser_download_url']
    if not safe_release_url(url, config['repository'], config['releaseTag']):
        raise ValueError('Audio URL does not belong to the configured release')
    return {'audio':url, 'audioStorage':'github-release', 'releaseAssetId':asset['id'],
            'releaseAssetName':asset['name'], 'releaseTag':config['releaseTag'], 'uploadedAt':asset.get('created_at', '')}


def publish_generated(root, pmcid, source_hash, raw):
    config = settings(root)
    if config.get('storage') != 'github-release':
        return None
    client = ReleaseClient(config['repository'])
    release = client.ensure_release(config)
    name = f'{pmcid}-auto-{source_hash[:16]}-{hashlib.sha256(raw).hexdigest()[:16]}.mp3'
    return release_fields(client.upload(release, name, raw), config)
