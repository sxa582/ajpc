#!/usr/bin/env python3
"""Backfill the current issue in small, durably committed generation batches."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from generate_briefings import ROOT, STATE_PATH, prepare, generate, read_json


def original_papers(index):
    return [entry for entry in index['articles']
            if entry.get('volume') == index['currentVolume']
            and entry.get('articleType') in {'Research Article', 'Brief Report'}]


def checkpoint(root, message):
    # Validate the whole published library before pushing each completed batch.
    subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_library.py', '-v'], cwd=root, check=True)
    paths = [STATE_PATH, 'data/podcasts.json', 'data/summaries.json', 'data/transcripts']
    if (root/'assets/podcasts').exists():
        paths.append('assets/podcasts')
    subprocess.run(['git', 'add', *paths], cwd=root, check=True)
    changed = subprocess.run(['git', 'diff', '--cached', '--quiet'], cwd=root)
    if changed.returncode == 1:
        subprocess.run(['git', 'commit', '-m', message], cwd=root, check=True)
        subprocess.run(['git', 'push'], cwd=root, check=True)
    elif changed.returncode:
        raise RuntimeError('Unable to inspect the publication checkpoint')


def main():
    index = read_json(ROOT / 'data/articles.json', {})
    config = read_json(ROOT / 'config/podcasts.json', {})
    podcasts = read_json(ROOT / 'data/podcasts.json', {})
    papers = original_papers(index)
    pending = [entry['pmcid'] for entry in papers if entry['pmcid'] not in podcasts]
    print(f'Volume {index["currentVolume"]}: {len(papers)} research articles/brief reports, {len(papers)-len(pending)} existing recordings, {len(pending)} missing.', flush=True)
    failures = 0
    with tempfile.TemporaryDirectory(prefix='ajpc-issue-') as directory:
        batch_path = Path(directory) / 'batch.json'
        for start in range(0, len(pending), config['maxEpisodesPerRun']):
            selected = pending[start:start + config['maxEpisodesPerRun']]
            print('Current issue batch: ' + ', '.join(selected), flush=True)
            batch = prepare(ROOT, config, batch_path, ','.join(selected))
            if not batch['items']:
                print('No episodes reserved; check permission, publication status, prior attempts, and budget.', flush=True)
                continue
            checkpoint(ROOT, 'Reserve bounded current-issue briefings')
            try:
                failures += generate(ROOT, config, batch)
            finally:
                checkpoint(ROOT, 'Publish checked current-issue briefings and record usage')
    podcasts = read_json(ROOT / 'data/podcasts.json', {})
    missing = [entry['pmcid'] for entry in papers if entry['pmcid'] not in podcasts]
    result = {'volume':index['currentVolume'], 'papers':len(papers), 'podcasts':len(papers)-len(missing), 'missing':missing}
    print(json.dumps(result), flush=True)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as summary:
            summary.write('## Current issue podcast coverage\n\n```json\n' + json.dumps(result, indent=2) + '\n```\n')
    return int(bool(missing) or bool(failures))


if __name__ == '__main__':
    raise SystemExit(main())
