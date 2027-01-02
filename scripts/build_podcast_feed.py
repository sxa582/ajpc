"""Build an episodic podcast RSS index from already-published AJPC recordings.
No generation, media upload, external account, or API spending occurs here.
"""
import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from urllib.request import Request, HTTPRedirectHandler, build_opener
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ITUNES = 'http://www.itunes.com/dtds/podcast-1.0.dtd'
ATOM = 'http://www.w3.org/2005/Atom'
PODCAST = 'https://podcastindex.org/namespace/1.0'
for prefix, uri in [('itunes', ITUNES), ('atom', ATOM), ('podcast', PODCAST)]:
    ET.register_namespace(prefix, uri)
AUDIO = re.compile(r'https://github\.com/sxa582/ajpc/releases/download/ajpc-briefings/(PMC\d+)[-A-Za-z0-9_.]*\.mp3\Z')
SOURCE_HASH = re.compile(r'[0-9a-f]{64}\Z')
STATE = 'data/podcast-feed-state.json'
FEED = 'podcast.xml'
ART = 'assets/podcast-cover-2027.jpg'


def load_json(root, path):
    return json.loads((root / path).read_text(encoding='utf-8'))


def eligible(article, recording):
    """Apply the site's recorded reuse permission and require validated, current MP3 data."""
    if not article or not recording or recording.get('available') is not True:
        return False
    pmcid = article.get('pmcid', '')
    url = AUDIO.fullmatch(str(recording.get('audio', '')))
    source = article.get('contentHash', '')
    if (not url or url.group(1) != pmcid or recording.get('audioStorage') != 'github-release'
            or not SOURCE_HASH.fullmatch(source) or recording.get('sourceHash') != source
            or not SOURCE_HASH.fullmatch(str(recording.get('audioSha256', '')))
            or not isinstance(recording.get('releaseAssetId'), int) or recording['releaseAssetId'] <= 0):
        return False
    license = article.get('license', '')
    if not re.fullmatch(r'CC BY(?:-NC(?:-ND)?)? (?:3|4)\.0', license):
        return False
    if not re.fullmatch(r'CC BY (?:3|4)\.0', license):
        if recording.get('permissionBasis') != 'owner-instruction' or not (recording.get('aiGenerated') or recording.get('ownerProvided')):
            return False
    length, duration = recording.get('audioBytes'), recording.get('durationSeconds')
    return (isinstance(length, int) and not isinstance(length, bool) and 1000 <= length <= 100*1024*1024
            and isinstance(duration, (int, float)) and not isinstance(duration, bool) and 10 <= duration <= 1800
            and bool(article.get('title')) and bool(article.get('authorNames') or article.get('authorsShort')))


def validate_config(config):
    if config.get('releaseMode', 'scheduled') not in ('scheduled', 'immediate'):
        raise ValueError('Invalid podcast publication mode')
    if (not 1 <= config['launchCount'] <= 15 or len(config['releaseWeekdays']) != len(set(config['releaseWeekdays']))
            or not 3 <= len(config['releaseWeekdays']) <= 5 or any(day not in range(7) for day in config['releaseWeekdays'])):
        raise ValueError('Invalid launch or publication cadence')
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', config.get('ownerEmail', '')):
        raise ValueError('A platform verification email is required')
    if len(config['launchEpisodeIds']) != len(set(config['launchEpisodeIds'])) or any(not re.fullmatch(r'PMC\d+', value) for value in config['launchEpisodeIds']):
        raise ValueError('Invalid launch article IDs')


class MediaRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None and req.get_method() == 'HEAD':
            redirected.method = 'HEAD'
        return redirected


def verify_media(recording):
    """Check a public HEAD and a two-byte range request; never download the full MP3."""
    url, size = recording['audio'], recording['audioBytes']
    headers = {'User-Agent': 'AJPC-Podcast-Feed/1.0', 'Accept-Encoding': 'identity'}
    opener = build_opener(MediaRedirect())
    try:
        with opener.open(Request(url, headers=headers, method='HEAD'), timeout=20) as response:
            if response.status != 200 or int(response.headers.get('Content-Length', '0')) != size:
                return False
        with opener.open(Request(url, headers={**headers, 'Range': 'bytes=0-1'}), timeout=20) as response:
            return (response.status == 206 and response.headers.get('Content-Range') == f'bytes 0-1/{size}'
                    and len(response.read(2)) == 2)
    except (OSError, ValueError):
        return False


def ranked_candidates(index, recordings):
    active = {str(v) for v in [index.get('currentVolume'), *index.get('forthcomingVolumes', [])] if v}
    candidates = [a for a in index['articles'] if eligible(a, recordings.get(a['pmcid']))]
    return sorted(candidates, key=lambda a: (str(a.get('volume')) in active, a.get('articleType') in ('Research Article', 'Review Article', 'Brief Report'), a.get('published', ''), a['pmcid']), reverse=True)


def select_new(index, recordings, state, config, now, verify):
    """Release all eligible media immediately, or use the legacy scheduled mode."""
    validate_config(config)
    if now.tzinfo is None:
        raise ValueError('Use a timezone-aware release timestamp')
    today = now.astimezone(timezone.utc).date().isoformat()
    published = state['published']
    immediate = config.get('releaseMode', 'scheduled') == 'immediate'
    if not immediate and state.get('lastReleaseDay') == today:
        return []
    launch = not published
    if not immediate and not launch and now.astimezone(timezone.utc).weekday() not in config['releaseWeekdays']:
        return []
    choices = ranked_candidates(index, recordings)
    by_id = {a['pmcid']: a for a in choices}
    preferred = [by_id[i] for i in config['launchEpisodeIds'] if i in by_id] if launch else []
    expected = config['launchCount'] if launch else 1
    selected = []
    seen = set(published)
    used_audio = {recordings[i]['audio'] for i in published if i in recordings and recordings[i].get('audio')}
    if immediate:
        # Preflight every distinct, current, previously unpublished recording.
        # Bounded concurrency keeps a large archive release efficient without
        # changing the streaming validation or the deterministic episode order.
        pending = []
        for article in preferred + choices:
            pmcid = article['pmcid']
            if pmcid in seen:
                continue
            seen.add(pmcid)
            audio = recordings[pmcid]['audio']
            if audio in used_audio:
                continue
            used_audio.add(audio)
            pending.append(pmcid)
        if pending:
            with ThreadPoolExecutor(max_workers=6) as pool:
                for pmcid, passed in zip(pending, pool.map(verify, (recordings[i] for i in pending))):
                    if passed:
                        selected.append(pmcid)
                    else:
                        print(f'{pmcid}: streaming preflight failed; not released')
    else:
        checked = 0
        for article in preferred + choices:
            pmcid = article['pmcid']
            if pmcid in seen:
                continue
            seen.add(pmcid)
            audio = recordings[pmcid]['audio']
            if audio in used_audio:
                continue
            if checked >= expected + 8:
                break
            checked += 1
            if not verify(recordings[pmcid]):
                print(f'{pmcid}: streaming preflight failed; not released')
                continue
            selected.append(pmcid)
            used_audio.add(audio)
            if len(selected) == expected:
                break
        if launch and len(selected) < expected:
            raise RuntimeError(f'Launch requires {expected} streaming-validated recordings, found {len(selected)}')
    if selected:
        state['lastReleaseDay'] = today
        # Keep the selection order in the feed; existing episode dates stay stable.
        next_number = max((entry['episode'] for entry in published.values()), default=0)
        for offset, pmcid in enumerate(reversed(selected)):
            next_number += 1
            pub = now.astimezone(timezone.utc).replace(microsecond=0) - timedelta(seconds=len(selected)-offset-1)
            published[pmcid] = {'publishedAt': pub.isoformat(), 'episode': next_number}
    return selected


def tag(parent, name, value=None, attrs=None):
    child = ET.SubElement(parent, name, attrs or {})
    if value is not None:
        child.text = str(value)
    return child


def itunes(parent, name, value=None, attrs=None):
    return tag(parent, '{'+ITUNES+'}'+name, value, attrs)


def render_feed(base, config, index, recordings, state):
    feed_url = base + '/' + FEED
    cover_url = base + '/' + ART
    show_url = base + '/briefings.html'
    rss = ET.Element('rss', {'version': '2.0'})
    channel = tag(rss, 'channel')
    tag(channel, 'title', config['title'])
    tag(channel, 'link', show_url)
    tag(channel, 'description', config['description'])
    tag(channel, 'language', config['language'])
    tag(channel, '{'+ATOM+'}link', attrs={'href': feed_url, 'rel': 'self', 'type': 'application/rss+xml'})
    itunes(channel, 'author', config['publisher'])
    itunes(channel, 'explicit', 'false')
    itunes(channel, 'type', 'episodic')
    itunes(channel, 'image', attrs={'href': cover_url})
    owner = itunes(channel, 'owner')
    itunes(owner, 'name', config['publisher'])
    itunes(owner, 'email', config['ownerEmail'])
    itunes(itunes(channel, 'category', attrs={'text': 'Health & Fitness'}), 'category', attrs={'text':'Medicine'})
    itunes(channel, 'category', attrs={'text':'Science'})
    image = tag(channel, 'image')
    tag(image, 'url', cover_url)
    tag(image, 'title', config['title'])
    tag(image, 'link', show_url)
    articles = {a['pmcid']: a for a in index['articles']}
    emitted_audio = set()
    valid = []
    for pmcid, entry in sorted(state['published'].items(), key=lambda pair: pair[1]['episode'], reverse=True):
        article, recording = articles.get(pmcid), recordings.get(pmcid)
        if not eligible(article, recording) or recording['audio'] in emitted_audio:
            # Keep ledger identity to avoid accidental re-publication of stale/withdrawn papers.
            continue
        emitted_audio.add(recording['audio'])
        valid.append((pmcid, entry, article, recording))
    if valid:
        tag(channel, 'lastBuildDate', format_datetime(max(datetime.fromisoformat(entry['publishedAt']) for _,entry,_,_ in valid)))
    for pmcid, entry, article, recording in valid:
        page = f'{base}/article-{pmcid}.html'
        item = tag(channel, 'item')
        tag(item, 'title', article['title'])
        tag(item, 'link', page)
        authors = article.get('authorNames') or []
        credit = ', '.join(authors[:8]) + (' et al.' if len(authors) > 8 else '') if authors else article['authorsShort']
        desc = [recording.get('description') or 'An educational audio companion to the source research.',
                f'Original article authors: {credit}.']
        if article.get('doi'):
            desc.append(f'DOI: {article["doi"]}.')
        desc.append(f'Read the article: {page}')
        desc.append('AI-assisted briefing and narration.' if recording.get('aiGenerated') else 'Educational audio briefing supplied to AJPC.')
        desc.append('Consult the peer-reviewed publication for methods, results, and limitations. Not individual medical advice.')
        tag(item, 'description', '\n\n'.join(desc))
        tag(item, 'guid', f'urn:ajpc:briefing:{pmcid}', {'isPermaLink':'false'})
        tag(item, 'pubDate', format_datetime(datetime.fromisoformat(entry['publishedAt'])))
        tag(item, 'enclosure', attrs={'url':recording['audio'], 'length':str(recording['audioBytes']), 'type':'audio/mpeg'})
        itunes(item, 'duration', str(round(recording['durationSeconds'])))
        itunes(item, 'episode', entry['episode'])
        itunes(item, 'episodeType', 'full')
        itunes(item, 'explicit', 'false')
        transcript = str(recording.get('transcript', ''))
        if recording.get('aiGenerated') and re.fullmatch(r'data/transcripts/'+pmcid+r'[-A-Za-z0-9_.]+\.txt', transcript):
            tag(item, '{'+PODCAST+'}transcript', attrs={'url':base+'/'+transcript, 'type':'text/plain', 'language':'en'})
    ET.indent(rss, space='  ')
    return ET.tostring(rss, encoding='utf-8', xml_declaration=True) + b'\n'


def build(root=ROOT, now=None, verify=verify_media):
    now = now or datetime.now(timezone.utc)
    index = load_json(root, 'data/articles.json')
    recordings = load_json(root, 'data/podcasts.json')
    config = load_json(root, 'config/podcast-feed.json')
    base = load_json(root, 'config/site.json')['baseUrl'].rstrip('/')
    if not (root / ART).is_file() or not base.startswith('https://'):
        raise ValueError('A public HTTPS site and cover are required')
    state = load_json(root, STATE) if (root / STATE).is_file() else {'published':{},'lastReleaseDay':None}
    selected = select_new(index, recordings, state, config, now, verify)
    output = render_feed(base, config, index, recordings, state)
    # Check before writing; the workflow commits both artifacts together.
    ET.fromstring(output)
    (root / FEED).write_bytes(output)
    (root / STATE).write_text(json.dumps(state, indent=2, sort_keys=True)+'\n', encoding='utf-8')
    count = len(ET.fromstring(output).findall('./channel/item'))
    print(f'Podcast feed: {count} available episodes; {len(selected)} newly released.')
    return count


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.parse_args()
    build()
