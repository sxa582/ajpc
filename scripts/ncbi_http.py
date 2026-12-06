"""Shared request pacing and bounded retries for the PMC import tools."""

from __future__ import annotations

import http.client
import time
import urllib.error
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone

_last_eutils_request: float | None = None
RETRYABLE_HTTP = {408, 429, 500, 502, 503, 504}


def request_bytes(request: urllib.request.Request, api_key: str | None = None,
                  timeout: int = 45, attempts: int = 4) -> bytes:
    """Pace *all* E-utilities calls, including reference enrichment."""
    global _last_eutils_request
    is_eutils = urllib.parse.urlparse(request.full_url).hostname == 'eutils.ncbi.nlm.nih.gov'
    for attempt in range(attempts):
        if is_eutils:
            interval = 0.11 if api_key else 0.37
            if _last_eutils_request is not None:
                time.sleep(max(0, interval - (time.monotonic() - _last_eutils_request)))
            _last_eutils_request = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except (urllib.error.URLError, http.client.IncompleteRead, TimeoutError, ConnectionError) as exc:
            retry_after = None
            if isinstance(exc, urllib.error.HTTPError):
                # E-utilities occasionally returns 400 for a valid, available record.
                # Retry it within the same bounded policy; persistent 400s still fail.
                if exc.code not in RETRYABLE_HTTP and not (is_eutils and exc.code == 400):
                    raise
                retry_after = exc.headers.get('Retry-After') if exc.headers else None
            if attempt + 1 == attempts:
                raise
            delay = 2 ** attempt
            if retry_after:
                try:
                    delay = max(delay, float(retry_after))
                except ValueError:
                    try:
                        delay = max(delay, (parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)).total_seconds())
                    except (ValueError, TypeError):
                        pass
            time.sleep(min(delay, 60))
    raise RuntimeError('Request attempts exhausted')
