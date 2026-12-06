#!/usr/bin/env python3
"""Synchronize eligible licensed AJPC articles from PMC into the static website."""

from __future__ import annotations

import argparse
import html as html_module
import json
import os
import re
import shutil
import sys
import tempfile
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_pmc import fetch_xml, normalize_pmcid, parse_article, write_article, download_assets, cloud_assets, enrich_reference_authors, LicenseRejected  # noqa: E402
from content_policy import requires_source_document  # noqa: E402
from source_document import preserve_source_document, transform  # noqa: E402
from ncbi_http import request_bytes  # noqa: E402
from briefing_content import fingerprint  # noqa: E402
from site_metadata import write_sitemap  # noqa: E402

ESEARCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
JOURNAL_QUERY = '"American Journal of Preventive Cardiology"[journal] AND open access[filter]'


def fetch_pmcids(email: str, api_key: str | None, limit: int | None = None) -> list[str]:
    params = {
        "db": "pmc",
        "term": JOURNAL_QUERY,
        "retmode": "json",
        "retmax": str(min(limit, 500) if limit else 500),
        "sort": "pub date",
        "tool": "ajpc-native-reader",
        "email": email,
    }
    if api_key:
        params["api_key"] = api_key
    ids: list[str] = []
    total: int | None = None
    while total is None or len(ids) < total:
        params['retstart'] = str(len(ids))
        request = urllib.request.Request(
            f'{ESEARCH_URL}?{urllib.parse.urlencode(params)}',
            headers={'User-Agent': f'AJPCNativeReader/1.0 ({email})', 'Accept': 'application/json'},
        )
        payload = json.loads(request_bytes(request, api_key))
        result = payload.get('esearchresult') or {}
        if 'count' not in result or 'idlist' not in result or result.get('errorlist') or payload.get('error'):
            raise RuntimeError('PMC ESearch returned an invalid search result')
        count = int(result['count'])
        expected = min(count, limit) if limit else count
        if total is not None and expected != total:
            raise RuntimeError('PMC search count changed during pagination; retry the sync')
        total = expected
        page = [normalize_pmcid(value) for value in result['idlist']][:total - len(ids)]
        if len(set(page)) != len(page) or set(page).intersection(ids):
            raise RuntimeError('PMC search returned duplicate records; index preserved')
        if not page and len(ids) < total:
            raise RuntimeError('PMC search returned an incomplete page; index preserved')
        ids.extend(page)
    return ids


def strip_html(value: str) -> str:
    value = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", html_module.unescape(value)).strip()


def article_abstract(article: dict[str, Any]) -> str:
    abstract = article.get("abstract") or []
    text = " ".join(strip_html(item.get("html") or item.get("text") or "") if isinstance(item, dict) else strip_html(str(item)) for item in abstract)
    if not text:
        for section in article.get("sections", []):
            for block in section.get("blocks", []):
                if block.get("type") == "paragraph":
                    text = strip_html(block.get("html") or block.get("text") or "")
                    if text:
                        break
            if text:
                break
    return text


def article_summary(article: dict[str, Any], max_chars: int = 360) -> str:
    text = article_abstract(article)
    return text if len(text) <= max_chars else text[: max_chars - 1].rstrip() + "…"


def classify_theme(article: dict[str, Any]) -> str:
    text = " ".join([article.get("title", ""), " ".join(article.get("keywords", []))]).lower()
    rules = [
        ("Digital Health & AI", ["artificial intelligence", "machine learning", "digital health", "wearable", "deep learning"]),
        ("Environment & Equity", ["pollution", "environment", "climate", "equity", "disparit", "social determinant"]),
        ("Cardio-Oncology", ["cancer", "oncology", "chemotherapy", "radiotherapy", "androgen deprivation"]),
        ("Hypertension", ["hypertension", "blood pressure"]),
        ("Obesity & Metabolism", ["obesity", "diabetes", "metabolic", "glp-1", "glp1", "weight"]),
        ("Lifestyle & Wellness", ["exercise", "physical activity", "diet", "nutrition", "sleep", "smoking", "lifestyle"]),
        ("Policy & Implementation", ["implementation", "policy", "guideline", "health system", "quality improvement", "cost-effectiveness"]),
        ("Lipids & Atherosclerosis", ["ldl", "lipid", "cholesterol", "atherosclero", "coronary calcium", "plaque", "statin"]),
    ]
    for theme, terms in rules:
        if any(term in text for term in terms):
            return theme
    return "General Prevention"


def index_entry(article: dict[str, Any]) -> dict[str, Any]:
    authors = [author.get("display", "") for author in article.get("authors", []) if author.get("display")]
    if len(authors) > 4:
        authors_short = f"{', '.join(authors[:3])}, et al."
    elif len(authors) > 1:
        authors_short = f"{', '.join(authors[:-1])}, and {authors[-1]}"
    else:
        authors_short = authors[0] if authors else ""
    return {
        "pmcid": article.get("pmcid", ""),
        "contentHash": fingerprint(article),
        "pmid": article.get("pmid", ""),
        "doi": article.get("doi", ""),
        "title": article.get("title", ""),
        "authorsShort": authors_short,
        "authorNames": authors,
        "published": article.get("published", ""),
        "volume": article.get("volume", ""),
        "issue": article.get("issue", ""),
        "issueDate": article.get('issueDate', ''),
        "articleNumber": article.get("articleNumber", ""),
        "articleType": article.get("articleType", "Article"),
        "theme": classify_theme(article),
        "license": article.get("license", "CC BY"),
        "fullTextFormat": article.get('fullTextFormat', 'html'),
        "abstractText": article_abstract(article),
        "summary": article_summary(article),
    }


def write_index(entries: list[dict[str, Any]], project_root: Path, as_of: date | None = None) -> Path:
    as_of = as_of or datetime.now(timezone.utc).date()
    for entry in entries:
        entry.pop('featured', None)
    entries.sort(key=lambda item: (item.get("published", ""), item.get("title", "")), reverse=True)
    if entries:
        entries[0]["featured"] = True
    issue_dates = {entry['volume']: entry['issueDate'] for entry in entries
                   if entry.get('volume') and entry.get('issueDate') and entry['issueDate'] <= as_of.isoformat()}
    current_volume = max(issue_dates, key=lambda volume: (issue_dates[volume], int(volume) if volume.isdigit() else 0)) if issue_dates else ''
    current_entries = [entry for entry in entries if not current_volume or str(entry.get("volume", "")) == current_volume]
    theme_order = list(dict.fromkeys(entry.get("theme", "General Prevention") for entry in current_entries))
    payload = {
        "journal": "American Journal of Preventive Cardiology",
        "currentVolume": current_volume,
        "currentIssueDate": issue_dates.get(current_volume, ''),
        "forthcomingVolumes": sorted({entry['volume'] for entry in entries if entry.get('issueDate', '') > as_of.isoformat() and entry.get('volume')}, key=lambda value: int(value) if value.isdigit() else 0),
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "themeOrder": theme_order,
        "articles": entries,
    }
    destination = project_root / "data" / "articles.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(destination)
    return destination


def prepare_source_article(article, xml_bytes, assets, stage):
    preserve_source_document(article, xml_bytes, assets, stage)
    article['contentHash'] = fingerprint(article)
    write_article(article, stage)
    return article


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--email", default=os.environ.get("NCBI_EMAIL", ""), help="Contact email required by NCBI (or set NCBI_EMAIL)")
    parser.add_argument("--api-key", default=os.environ.get("NCBI_API_KEY"), help="Optional NCBI API key")
    parser.add_argument("--limit", type=int, help="Explicitly limit this refresh (default: all PMC search results)")
    parser.add_argument("--pmcid", action="append", help="Import only a specific PMCID; repeatable")
    parser.add_argument("--download-assets", action="store_true", help="Download figure images into the website")
    parser.add_argument("--keep-going", action="store_true", help="Continue after an unexpected import error")
    parser.add_argument('--report', type=Path, default=Path('sync-report.json'), help='Machine-readable sync result, including failures')
    args = parser.parse_args()
    if not args.email:
        parser.error("Provide --email or set NCBI_EMAIL before contacting NCBI")
    if args.limit is not None and args.limit <= 0:
        parser.error('--limit must be positive')
    report: dict[str, Any] = {'startedAt': datetime.now(timezone.utc).isoformat(), 'status': 'failed',
                              'found': 0, 'imported': 0, 'skipped': 0, 'failures': [], 'warnings': [], 'exclusions': [], 'licenseCounts': {},
                              'scope': 'selected' if args.pmcid or args.limit else 'full'}
    try:
        pmcids = list(dict.fromkeys(normalize_pmcid(value) for value in args.pmcid)) if args.pmcid else fetch_pmcids(args.email, args.api_key, args.limit)
        report['found'] = len(pmcids)
        print(f'Found {len(pmcids)} PMC records', flush=True)
        if not pmcids:
            raise RuntimeError('PMC returned no records; existing library preserved')
        index_path = args.project_root / 'data' / 'articles.json'
        existing = json.loads(index_path.read_text(encoding='utf-8'))['articles'] if index_path.exists() else []
        entries = {entry['pmcid']: entry for entry in existing}
        report['retainedOutsideSearch'] = sorted(set(entries) - set(pmcids))
        # Publish only after the complete batch passes. A failed batch never replaces data or media.
        with tempfile.TemporaryDirectory(prefix='ajpc-sync-') as directory, ThreadPoolExecutor(max_workers=4) as source_workers:
            stage = Path(directory)
            pending_sources = {}
            # Compile NLM's shared read-only stylesheet on the main thread.
            transform()
            for relative in ('data', 'assets/pmc'):
                source = args.project_root / relative
                if source.exists():
                    shutil.copytree(source, stage / relative)
            for position, pmcid in enumerate(pmcids, start=1):
                print(f'[{position}/{len(pmcids)}] {pmcid}', flush=True)
                try:
                    xml_bytes = fetch_xml(pmcid, args.email, args.api_key)
                    article = parse_article(xml_bytes, pmcid)
                    if article['pmcid'] != pmcid or article['journal'] != 'American Journal of Preventive Cardiology':
                        raise ValueError('PMC returned an unexpected article identity or journal')
                    source_document_required = requires_source_document(article)
                    if not article.get('title') or (not source_document_required and not any(section.get('blocks') for section in article.get('sections', []))):
                        raise ValueError('PMC returned an article without readable body content')
                    if source_document_required:
                        future = source_workers.submit(prepare_source_article, article, xml_bytes, cloud_assets(article, args.email), stage)
                        pending_sources[future] = pmcid
                        continue
                    else:
                        enrich_reference_authors(article, args.email, args.api_key)
                    if args.download_assets and not source_document_required:
                        # Reuse version/ETag metadata only for matching figure filenames.
                        old_path = stage / 'data' / 'articles' / f'{pmcid}.json'
                        if old_path.exists():
                            old = json.loads(old_path.read_text(encoding='utf-8'))
                            cached = {Path(block.get('src', '')).name: block for section in old.get('sections', [])
                                      for block in section.get('blocks', []) if block.get('type') == 'figure'}
                            for section in article.get('sections', []):
                                for block in section.get('blocks', []):
                                    if block.get('type') == 'figure':
                                        previous = cached.get(Path(urllib.parse.urlparse(block.get('src', '')).path).name, {})
                                        for key in ('assetETag', 'sourceUrl'):
                                            if key in previous:
                                                block[key] = previous[key]
                        print(f'  downloaded {download_assets(article, stage, args.email)} figures', flush=True)
                    report['warnings'].extend({'pmcid': pmcid, 'message': warning} for warning in article.get('importWarnings', []))
                    write_article(article, stage)
                    entries[pmcid] = index_entry(article)
                    report['imported'] += 1
                    name = article.get('license', 'Unknown')
                    report['licenseCounts'][name] = report['licenseCounts'].get(name, 0) + 1
                except LicenseRejected as exc:
                    print(f'  skipped: {exc}', flush=True)
                    entries.pop(pmcid, None)
                    (stage / 'data' / 'articles' / f'{pmcid}.json').unlink(missing_ok=True)
                    report['skipped'] += 1
                    report['exclusions'].append({'pmcid': pmcid, 'reason': str(exc)})
                except Exception as exc:
                    report['failures'].append({'pmcid': pmcid, 'message': str(exc)})
                    print(f'  error: {exc}', file=sys.stderr, flush=True)
                    if not args.keep_going:
                        break
            for future in as_completed(pending_sources):
                pmcid = pending_sources[future]
                try:
                    article = future.result()
                    entries[pmcid] = index_entry(article)
                    report['imported'] += 1
                    name = article['license']
                    report['licenseCounts'][name] = report['licenseCounts'].get(name, 0) + 1
                    print(f'  {pmcid}: preserved original XML and complete source HTML', flush=True)
                except Exception as exc:
                    report['failures'].append({'pmcid': pmcid, 'message': str(exc)})
                    print(f'  {pmcid} source error: {exc}', file=sys.stderr, flush=True)
            if report['failures']:
                raise RuntimeError(f'{len(report["failures"])} article imports failed; existing library preserved')
            if not report['imported'] or not entries:
                raise RuntimeError('No eligible articles imported; existing library preserved')
            write_index(list(entries.values()), stage)
            # The site is published from one Git commit after this succeeds.
            for relative in ('data', 'assets/pmc'):
                source = stage / relative
                if source.exists():
                    shutil.copytree(source, args.project_root / relative, dirs_exist_ok=True)
            for entry in existing:
                if entry['pmcid'] not in entries:
                    (args.project_root / 'data' / 'articles' / f'{entry["pmcid"]}.json').unlink(missing_ok=True)
            write_sitemap(list(entries.values()), args.project_root)
            report.update(status='success', indexed=len(entries))
            print(f'Published {len(entries)} licensed articles', flush=True)
        return 0
    except Exception as exc:
        report['error'] = str(exc)
        print(str(exc), file=sys.stderr, flush=True)
        return 1
    finally:
        report['finishedAt'] = datetime.now(timezone.utc).isoformat()
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == "__main__":
    raise SystemExit(main())
