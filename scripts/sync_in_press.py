#!/usr/bin/env python3
"""Mirror AJPC RSS metadata into the static site; full text remains at ScienceDirect."""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

FEED_URL = 'https://rss.sciencedirect.com/publication/science/26666677'
JOURNAL = 'American Journal of Preventive Cardiology'
START = '<!-- ajpc-rss:start -->'
END = '<!-- ajpc-rss:end -->'
MAX_BYTES = 4 * 1024 * 1024
PII = re.compile(r'/science/article/pii/(S26666677[0-9]{7}[0-9X])/?$', re.I)


class DescriptionText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.suppressed = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.suppressed += 1
        if tag in ('p', 'br', 'div', 'li'):
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script', 'style') and self.suppressed:
            self.suppressed -= 1
        if tag in ('p', 'div', 'li'):
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.suppressed:
            self.parts.append(data)


def text(value):
    parser = DescriptionText()
    parser.feed(value or '')
    return '\n'.join(' '.join(line.split()) for line in ''.join(parser.parts).splitlines() if line.strip())


def field(description, name):
    for line in description.splitlines():
        match = re.match(re.escape(name) + r'\s*:\s*(.*)$', line, re.I)
        if match:
            return match.group(1).strip()
    return ''


def article_links(value):
    parsed = urlparse(value)
    match = PII.fullmatch(parsed.path)
    if parsed.scheme != 'https' or parsed.hostname not in ('www.sciencedirect.com', 'sciencedirect.com') or parsed.username or parsed.password or parsed.port not in (None, 443) or not match:
        raise ValueError('Unexpected article URL in AJPC feed')
    pii = match.group(1).upper()
    canonical = f'https://www.sciencedirect.com/science/article/pii/{pii}'
    return pii, canonical, canonical + '/pdfft?isDTMRedir=true&download=true'


def parse_feed(raw):
    if len(raw) > MAX_BYTES or re.search(br'<!\s*(?:DOCTYPE|ENTITY)\b', raw, re.I):
        raise ValueError('Oversized or unsafe feed')
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError('Malformed RSS; existing list preserved') from exc
    channel = root.find('channel') if root.tag == 'rss' else None
    if channel is None or JOURNAL.casefold() not in text(channel.findtext('title', '')).casefold():
        raise ValueError('Unexpected RSS journal')
    items = channel.findall('item')
    if not items:
        raise ValueError('Empty feed; existing list preserved')
    articles = []
    seen = set()
    for item in items:
        title = ' '.join(text(item.findtext('title', '')).split())
        description = text(item.findtext('description', ''))
        source = field(description, 'Source')
        published = field(description, 'Publication date')
        creators = [text(node.text or '') for node in item.findall('{http://purl.org/dc/elements/1.1/}creator')]
        authors = [value for value in creators if value] or [value.strip() for value in field(description, 'Author(s)').split(',') if value.strip()]
        if not title or not authors or not published or JOURNAL.casefold() not in source.casefold():
            raise ValueError('Incomplete RSS article metadata; existing list preserved')
        pii, article_url, pdf_url = article_links(item.findtext('link', '').strip())
        if pii in seen:
            continue
        seen.add(pii)
        volume = re.search(r'\bVolume\s+(\d+)\b', source, re.I)
        articles.append({
            'pii': pii, 'title': title, 'authors': authors, 'publicationDate': published,
            'source': source, 'volume': volume.group(1) if volume else '',
            'status': 'Available online' if not volume and re.search(r'available online', published, re.I) else 'Issue assigned',
            'articleUrl': article_url, 'pdfUrl': pdf_url,
        })
    return {
        'journal': JOURNAL, 'sourceUrl': FEED_URL,
        'sourceBuildDate': channel.findtext('lastBuildDate', '').strip(),
        'articles': articles,
    }


def render_section(payload):
    escape = html.escape
    cards = []
    for article in payload['articles']:
        volume = f"Volume {article['volume']} · " if article['volume'] else ''
        cards.append(f'''          <li class="rss-article">
            <article aria-labelledby="rss-{escape(article['pii'])}">
              <p class="rss-article-meta">{escape(volume + article['publicationDate'])}</p>
              <h3 id="rss-{escape(article['pii'])}">{escape(article['title'])}</h3>
              <p class="rss-article-authors">{escape(', '.join(article['authors']))}</p>
              <div class="rss-article-links"><a class="text-link" href="{escape(article['pdfUrl'], quote=True)}" target="_blank" rel="noopener noreferrer">Full text PDF <span aria-hidden="true">↗</span></a><a href="{escape(article['articleUrl'], quote=True)}" target="_blank" rel="noopener noreferrer">ScienceDirect details <span aria-hidden="true">↗</span></a></div>
            </article>
          </li>''')
    updated = payload['generatedAt']
    return f'''{START}
    <section class="rss-section" id="articles-in-press" aria-labelledby="rss-heading">
      <div class="container">
        <div class="section-heading"><div><div class="kicker">Latest from ScienceDirect</div><h1 id="rss-heading">Articles in Press &amp; latest online</h1></div><a class="text-link" href="{FEED_URL}" target="_blank" rel="noopener noreferrer">RSS feed</a></div>
        <p class="rss-intro">Browse all articles in the publisher’s RSS feed, including articles in press and issues in progress that may not yet be available in PMC. Full text PDFs open on ScienceDirect.</p>
        <div class="rss-controls" id="rss-controls" hidden><label for="rss-search">Search these articles<input id="rss-search" type="search" placeholder="Search titles, authors or volume" /></label><p id="rss-count" role="status" aria-live="polite"></p></div>
        <ol class="rss-article-list" id="rss-articles">
{chr(10).join(cards)}
        </ol>
        <button class="btn btn-outline" id="rss-show-more" type="button" aria-controls="rss-articles" hidden>Show more articles</button>
        <p class="source-note rss-source">Source: ScienceDirect publisher RSS · {len(payload['articles'])} articles · List updated <time datetime="{escape(updated, quote=True)}">{escape(updated[:10])}</time>. Metadata and feed order are supplied by the publisher; this is not the complete AJPC archive. <a href="index.html#library">Browse the PMC library</a>.</p>
      </div>
    </section>
{END}'''


def refresh(root, raw):
    payload = parse_feed(raw)
    destination = root / 'data' / 'in-press.json'
    index_path = root / 'articles-in-press.html'
    index = index_path.read_text(encoding='utf-8')
    if index.count(START) != 1 or index.count(END) != 1 or index.index(START) >= index.index(END):
        raise ValueError('RSS section markers missing or duplicated; site preserved')
    previous = json.loads(destination.read_text(encoding='utf-8')) if destination.exists() else {}
    comparable = {key: value for key, value in payload.items() if key != 'sourceBuildDate'}
    old_comparable = {key: value for key, value in previous.items() if key not in ('generatedAt', 'sourceBuildDate')}
    # Avoid commits for a new feed timestamp when metadata and ordering are unchanged.
    if previous and comparable == old_comparable:
        payload['generatedAt'] = previous['generatedAt']
        payload['sourceBuildDate'] = previous.get('sourceBuildDate', '')
    else:
        payload['generatedAt'] = datetime.now(timezone.utc).isoformat()
    rendered = render_section(payload)
    updated = index[:index.index(START)] + rendered + index[index.index(END) + len(END):]
    encoded = json.dumps(payload, ensure_ascii=False, indent=2) + '\n'
    destination.parent.mkdir(parents=True, exist_ok=True)
    # All parsing/rendering succeeds before replacing either tracked output.
    if not destination.exists() or destination.read_text(encoding='utf-8') != encoded:
        temporary = destination.with_suffix('.json.tmp')
        temporary.write_text(encoded, encoding='utf-8')
        temporary.replace(destination)
    if updated != index:
        temporary = index_path.with_suffix('.html.tmp')
        temporary.write_text(updated, encoding='utf-8')
        temporary.replace(index_path)
    return len(payload['articles'])


def fetch_feed():
    request = urllib.request.Request(FEED_URL, headers={'User-Agent': 'AJPC-RSS-Reader/1.0', 'Accept': 'application/rss+xml, application/xml, text/xml'})
    with urllib.request.urlopen(request, timeout=45) as response:
        if urlparse(response.url).hostname != 'rss.sciencedirect.com':
            raise ValueError('Unexpected feed redirect')
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('Feed exceeded size limit')
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--feed-file', type=Path, help='Offline XML fixture instead of a network request')
    args = parser.parse_args()
    try:
        count = refresh(args.project_root, args.feed_file.read_bytes() if args.feed_file else fetch_feed())
    except Exception as exc:
        print(f'RSS refresh failed; published list retained: {exc}', file=sys.stderr)
        return 1
    print(f'Updated AJPC RSS list: {count} articles')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
