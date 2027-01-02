#!/usr/bin/env python3
"""Backfill current and upcoming issues in small, durably committed generation batches."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from decimal import Decimal
from datetime import datetime, timezone

from generate_briefings import ROOT, STATE_PATH, prepare, generate, read_json, active_volume_ids, legacy_review_rejection, accounted_cost, validate_config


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


def recovery_requests(index, podcasts, state, config):
    """One explicit retry/replacement per exact approved source and attempt set."""
    entries = {entry['pmcid']:entry for entry in index['articles']}
    requests = config.get('recoveryRequests', {})
    if not isinstance(requests, dict) or len(requests) > 10:
        raise ValueError('Recovery requests must be a bounded PMCID mapping')
    pending = []
    for pmcid, request in requests.items():
        if not re.fullmatch(r'PMC\d+', pmcid) or not isinstance(request, dict):
            raise ValueError('Invalid recovery request')
        source_hash = request.get('sourceHash', '')
        old_hash = request.get('replaceStaleSuppliedHash', '')
        expected = request.get('expectedFailedReservationIds', [])
        if (not re.fullmatch(r'[a-f0-9]{64}', source_hash)
                or (old_hash and not re.fullmatch(r'[a-f0-9]{64}', old_hash))
                or not isinstance(expected, list) or any(not isinstance(value,str) or not re.fullmatch(r'[a-f0-9]{32}',value) for value in expected)):
            raise ValueError('Invalid exact-version recovery data')
        if entries.get(pmcid, {}).get('contentHash') != source_hash:
            continue
        existing = podcasts.get(pmcid, {})
        if existing.get('sourceHash') == source_hash:
            continue
        if old_hash and (existing.get('ownerProvided') is not True or existing.get('sourceHash') != old_hash):
            continue
        if not old_hash and (not existing.get('aiGenerated') or not expected):
            continue
        attempts = [item for item in state['reservations'] if item['pmcid'] == pmcid and item['sourceHash'] == source_hash]
        if (sorted(item['id'] for item in attempts) != sorted(expected)
                or any(item['status'] != 'failed' or not item.get('usageSettled') for item in attempts)):
            continue
        pending.append((pmcid, old_hash))
    return pending


def reservation_slots(config, state):
    """Number of additional episodes the existing monthly safeguards permit."""
    month = datetime.now(timezone.utc).strftime('%Y-%m')
    reservations = [item for item in state['reservations'] if item['month'] == month]
    spent = sum((accounted_cost(item) for item in reservations), Decimal(0))
    reserve = Decimal(str(config['reservationUsdPerEpisode']))
    if reserve <= 0:
        raise ValueError('Episode reservation must be positive')
    remaining = Decimal(str(config['monthlyBudgetUsd'])) - spent
    return max(0, min(config['maxEpisodesPerMonth'] - len(reservations), int(remaining // reserve)))


def can_reserve(config, state):
    return reservation_slots(config, state) > 0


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


def process_pending(pending, config, deadline, replace_stale_supplied_hash=None):
    """Complete durable batches until candidates, monthly funds, or time run out."""
    attempted = failures = offset = 0
    reason = 'candidates-exhausted'
    with tempfile.TemporaryDirectory(prefix='ajpc-issue-') as directory:
        batch_path = Path(directory) / 'batch.json'
        while offset < len(pending):
            state = read_json(ROOT / STATE_PATH, {'seen': {}, 'reservations': []})
            if not config['enabled']:
                reason = 'disabled'
                break
            slots = reservation_slots(config, state)
            if not slots:
                reason = 'monthly-limit'
                break
            # Stop before reserving a new batch. Previously paid/reserved work
            # has already reached a durable checkpoint, and the runner has
            # time left for its final publication and cleanup steps.
            if time.monotonic() >= deadline:
                reason = 'time-limit'
                break
            size = min(config['maxEpisodesPerRun'], slots)
            selected = pending[offset:offset + size]
            offset += len(selected)
            print('Issue backfill batch: ' + ', '.join(selected), flush=True)
            if replace_stale_supplied_hash:
                batch = prepare(ROOT, config, batch_path, ','.join(selected), replace_stale_supplied_hash)
            else:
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
    return attempted, failures, reason


def should_continue(reason, attempted, remaining, config, state):
    # Only resume a time-limited run that actually made progress. Never loop
    # indefinitely on a blocked source, disabled generation, or depleted budget.
    return (reason == 'time-limit' and attempted > 0 and remaining > 0
            and config['enabled'] and can_reserve(config, state))


def main():
    index = read_json(ROOT / 'data/articles.json', {})
    config = read_json(ROOT / 'config/podcasts.json', {})
    podcasts = read_json(ROOT / 'data/podcasts.json', {})
    state = read_json(ROOT / STATE_PATH, {'seen': {}, 'reservations': []})
    if config['enabled']:
        validate_config(config)
    papers = active_papers(index)
    pending = pending_papers(index, podcasts, state)
    volumes = sorted(active_volume_ids(index), key=lambda value: int(value) if value.isdigit() else 99999)
    minutes = config.get('maxBackfillMinutesPerRun', 120)
    if type(minutes) is not int or not 1 <= minutes <= 120:
        raise ValueError('Backfill soft time limit must be between 1 and 120 minutes')
    deadline = time.monotonic() + minutes * 60
    print(f'Volumes {", ".join(volumes)}: {len(papers)} papers, {len(pending)} eligible missing or updated recordings.', flush=True)
    attempted, failures, reason = process_pending(pending, config, deadline)
    # Explicit recovery runs only after normal candidates and uses the same
    # budget, publication checks, feedback, and durable reservation checkpoints.
    # Reload the ledger; a request is consumed by its first new reservation.
    recovery = recovery_requests(index, read_json(ROOT / 'data/podcasts.json', {}),
                                 read_json(ROOT / STATE_PATH, {'seen': {}, 'reservations': []}), config)
    for pmcid, old_hash in recovery:
        recovered, failed, recovery_reason = process_pending([pmcid], config, deadline, old_hash or None)
        attempted += recovered
        failures += failed
        print(f'{pmcid}: explicit version recovery stopped: {recovery_reason}', flush=True)
    print(f'Backfill stopped: {reason}.', flush=True)
    podcasts = read_json(ROOT / 'data/podcasts.json', {})
    state = read_json(ROOT / STATE_PATH, {'seen': {}, 'reservations': []})
    missing = [entry['pmcid'] for entry in papers if entry['pmcid'] not in podcasts]
    remaining = len(pending_papers(index, podcasts, state))
    continuation = should_continue(reason, attempted, remaining, config, state)
    result = {'volumes':volumes, 'papers':len(papers), 'podcasts':len(papers)-len(missing),
              'attempted':attempted, 'batchesWithFailures':failures, 'missing':missing,
              'eligibleRemaining':remaining, 'stopReason':reason, 'continuationNeeded':continuation}
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
            output.write(f'continue_backfill={str(continuation).lower()}\n')
    print(json.dumps(result), flush=True)
    if remaining and reason == 'candidates-exhausted':
        print(f'::warning::{remaining} candidate briefings remain after the pass; inspect the per-paper reservation and publication-status diagnostics.', flush=True)
    if failures:
        print(f'::warning::{failures} backfill batches had individual failures; successful episodes were published and errors recorded.', flush=True)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as summary:
            summary.write('## Current and upcoming issue briefing coverage\n\n```json\n' + json.dumps(result, indent=2) + '\n```\n')
    # Running out of the allotted budget, reaching the soft time limit, or
    # individual article failures must not prevent successful recordings from
    # being deployed. Infrastructure and checkpoint failures still raise.
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
