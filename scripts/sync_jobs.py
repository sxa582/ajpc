#!/usr/bin/env python3
"""Refresh a small metadata-only preview of the public ASPC Career Center."""

import argparse
import json
import re
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

from ncbi_http import request_bytes

SOURCE_URL = 'https://careers.aspconline.org/jobs/'
VOID_TAGS = {'img', 'br', 'hr', 'input', 'meta', 'link', 'source', 'wbr', 'area', 'base', 'embed', 'param', 'track', 'col'}


class JobsParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.jobs = []
        self.card = None
        self.stack = []

    def handle_starttag(self, tag, attributes):
        attributes = dict(attributes)
        classes = set(attributes.get('class', '').split())
        if self.card is None:
            if 'job-card' not in classes:
                return
            job_id = attributes.get('data-job-id', '')
            if not job_id.isdigit():
                return
            self.card = {'id': job_id, 'title': [], 'employer': [], 'location': []}
            self.stack = []
        field = next((field for name, field in [('company-name', 'employer'), ('job-title', 'title'), ('meta-location', 'location')] if name in classes), None)
        if field == 'title' and attributes.get('title'):
            self.card['fullTitle'] = attributes['title']
        if tag not in VOID_TAGS:
            self.stack.append((tag, field))

    def handle_data(self, text):
        if self.card is not None:
            field = next((field for _, field in reversed(self.stack) if field), None)
            if field:
                self.card[field].append(text)

    def handle_endtag(self, tag):
        if self.card is None:
            return
        matches = [index for index, (name, _) in enumerate(self.stack) if name == tag]
        if not matches:
            return
        del self.stack[matches[-1]:]
        if not self.stack:
            card = self.card
            self.card = None
            job = {field: re.sub(r'\s+', ' ', ''.join(card[field])).strip() for field in ('title', 'employer', 'location')}
            job['title'] = card.get('fullTitle') or job['title']
            if all(job.values()):
                job.update(id=card['id'], url=f'{SOURCE_URL}?job_id={card["id"]}')
                self.jobs.append(job)


def parse_jobs(source: str) -> list[dict[str, str]]:
    parser = JobsParser()
    parser.feed(source)
    unique = {job['id']: job for job in parser.jobs}
    if not unique:
        raise ValueError('No valid ASPC job cards found; existing preview preserved')
    return list(unique.values())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--html-file', type=Path, help='Parse a saved public board page for testing')
    args = parser.parse_args()
    source = args.html_file.read_text(encoding='utf-8') if args.html_file else request_bytes(urllib.request.Request(SOURCE_URL, headers={'User-Agent': 'AJPC-Career-Preview/1.0'})).decode('utf-8')
    jobs = parse_jobs(source)[:6]
    payload = {'source': 'ASPC Career Center', 'sourceUrl': SOURCE_URL, 'checkedAt': datetime.now(timezone.utc).isoformat(), 'jobs': jobs}
    destination = args.project_root / 'data' / 'jobs.json'
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(destination)
    print(f'Updated {len(jobs)} ASPC job previews')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
