#!/usr/bin/env python3
"""Backfill current and upcoming issues in small, durably committed generation batches."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from decimal import Decimal
from datetime import datetime, timezone

from generate_briefings import ROOT, STATE_PATH, prepare, generate, read_json, active_volume_ids, legacy_review_rejection, accounted_cost


def active_papers(index):
    volumes = active_volume_ids(index)
    if not volumes:
        return []
    papers = [entry for entry in index['articles'] if str(entry.get('volume', '')) in volumes]
    # First prioritize research and brief reports, then the other article types;
    # fill the current issue before upcoming issues within each priority.
    priority = {'Research Article': 0, 'Brief Report': 0, 'Review Article': 1, 'Editorial': 2, 'Discussion': 2, 'Letter': 3}
    return sorted(papers, key=lambda entry: (priority.get(entry.get('articleType'), 3),
        int(entry['volume']) if str(entry['volume']).isdigit() else 99999))


def pending_papers(index, podcasts, state):
    """Missing/updated sources that have not already consumed a known attempt."""
    pending = []
    for entry in active_papers(index):
        pmcid = entry['pmcid']
        existing = podcasts.get(pmcid)
        if existing and (not existing.get('aiGenerated') or existing.get('sourceHash') == entry.get('contentHash')):
            continue
        attempts = [item for item in state['reservations'] if item['pmcid'] == pmcid and item['sourceHash'] == entry.get('contentHash')]
        if attempts and not legacy_review_rejection(attempts):
            continue
        pending.append(pmcid)
    return pending


def can_reserve(config, state):
    month = datetime.now(timezone.utc).strftime('%Y-%m')
    reservations = [item for item in state['reservations'] if item['month'] == month]
    spent = sum((accounted_cost(item) for item in reservations), Decimal(0))
    return len(reservations) < config['maxEpisodesPerMonth'] and spent + Decimal(str(config['reservationUsdPerEpisode'])) <= Decimal(str(config['monthlyBudgetUsd']))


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
    state = read_json(ROOT / STATE_PATH, {'seen': {}, 'reservations': []})
    papers = active_papers(index)
    pending = pending_papers(index, podcasts, state)
    volumes = sorted(active_volume_ids(index), key=lambda value: int(value) if value.isdigit() else 99999)
    cap = config.get('maxBackfillAttemptsPerRun', 24)
    if not isinstance(cap, int) or not 1 <= cap <= 24:
        raise ValueError('Backfill permits at most 24 paid attempts in one workflow')
    print(f'Volumes {", ".join(volumes)}: {len(papers)} papers, {len(pending)} eligible missing or updated recordings.', flush=True)
    failures = 0
    attempted = 0
    with tempfile.TemporaryDirectory(prefix='ajpc-issue-') as directory:
        batch_path = Path(directory) / 'batch.json'
        batch_size = config['maxEpisodesPerRun']
        for start in range(0, len(pending), batch_size):
            state = read_json(ROOT / STATE_PATH, {'seen': {}, 'reservations': []})
            if not config['enabled'] or attempted >= cap or not can_reserve(config, state):
                print('Backfill paused at the configured workflow or monthly limit.', flush=True)
                break
            selected = pending[start:start + min(batch_size, cap - attempted)]
            print('Issue backfill batch: ' + ', '.join(selected), flush=True)
            batch = prepare(ROOT, config, batch_path, ','.join(selected))
            if not batch['items']:
                print('No episodes reserved; check publication status, source availability, prior attempts, and budget.', flush=True)
                continue
            attempted += len(batch['items'])
            checkpoint(ROOT, 'Reserve bounded issue backfill briefings')
            try:
                failures += generate(ROOT, config, batch)
            finally:
                checkpoint(ROOT, 'Publish generated issue briefings and record usage')
    podcasts = read_json(ROOT / 'data/podcasts.json', {})
    state = read_json(ROOT / STATE_PATH, {'seen': {}, 'reservations': []})
    missing = [entry['pmcid'] for entry in papers if entry['pmcid'] not in podcasts]
    result = {'volumes':volumes, 'papers':len(papers), 'podcasts':len(papers)-len(missing),
              'attempted':attempted, 'batchesWithFailures':failures, 'missing':missing,
              'eligibleRemaining':len(pending_papers(index,podcasts,state))}
    print(json.dumps(result), flush=True)
    if failures:
        print(f'::warning::{failures} backfill batches had individual failures; successful episodes were published and errors recorded.', flush=True)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as summary:
            summary.write('## Current and upcoming issue briefing coverage\n\n```json\n' + json.dumps(result, indent=2) + '\n```\n')
    # Running out of the allotted budget, reaching the batch limit, or
    # individual article failures must not prevent successful recordings from
    # being deployed. Infrastructure and checkpoint failures still raise.
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
