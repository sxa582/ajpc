#!/usr/bin/env python3
"""Repair existing figure files and backfill issue dates from the PMC Cloud Service.

Run on a branch and review the resulting Git diff before publishing.
"""

import argparse
import json
import urllib.request
from pathlib import Path

from import_pmc import cloud_assets, download_assets, parse_article, write_article
from ncbi_http import request_bytes
from sync_ajpc import index_entry, write_index


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--email', default='', help='Optional contact address for asset requests')
    parser.add_argument('--refresh-issue-dates', action='store_true', help='Backfill missing collection/print dates')
    args = parser.parse_args()
    payload = json.loads((args.project_root / 'data' / 'articles.json').read_text(encoding='utf-8'))
    entries = []
    failures = []
    repaired = 0
    for position, entry in enumerate(payload['articles'], 1):
        pmcid = entry['pmcid']
        print(f'[{position}/{len(payload["articles"])}] {pmcid}', flush=True)
        try:
            path = args.project_root / 'data' / 'articles' / f'{pmcid}.json'
            article = json.loads(path.read_text(encoding='utf-8'))
            if args.refresh_issue_dates and not article.get('issueDate'):
                objects = cloud_assets(article, args.email)
                xml_assets = [value for key, value in objects.items() if key.endswith('.xml') and key.startswith(pmcid + '.')]
                if len(xml_assets) != 1:
                    raise RuntimeError('Expected one versioned PMC XML record')
                source = xml_assets[0]['url']
                fresh = parse_article(request_bytes(urllib.request.Request(source, headers={'User-Agent': 'AJPCNativeReader/1.0'})), pmcid)
                if fresh['pmcid'] != pmcid or fresh['doi'] != article['doi']:
                    raise ValueError('PMC source identity does not match the local article')
                article['issueDate'] = fresh['issueDate']
                article['pmcidVersion'] = fresh['pmcidVersion'] or source.split('/')[-2]
            repaired += download_assets(article, args.project_root, args.email, repair_only=True)
            write_article(article, args.project_root)
            entries.append(index_entry(article))
        except Exception as exc:
            failures.append({'pmcid': pmcid, 'error': str(exc)})
            print(f'  error: {exc}', flush=True)
    if not failures:
        write_index(entries, args.project_root)
    print(json.dumps({'repairedImages': repaired, 'articles': len(entries), 'failures': failures}), flush=True)
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
