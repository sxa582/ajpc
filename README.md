# AJPC Native Article Reader

This project converts the supplied AJPC landing-page concept into a static journal website that can display eligible **CC BY, CC BY-NC, and CC BY-NC-ND** articles for this noncommercial site directly on the AJPC domain.

## What is included

- `index.html` — redesigned AJPC landing page and searchable article library
- `article.html` — native full-text article reader
- `article-PMC….html` — static, paper-specific sharing/citation pages using the native reader (see [preview generation](docs/article-previews.md))
- `aspc-abstracts.html` — searchable ASPC congress collection, with 175 individual abstract pages (see [import and source details](docs/aspc-abstracts.md))
- `assets/styles.css` — visual system adapted from the supplied template
- `assets/site.js` — issue feed, search, topic filtering, and internal article links
- `assets/article.js` — article rendering, table of contents, citation copy, print view, figures, tables, and references
- `data/articles.json` — journal article index
- `data/articles/PMC....json` — one structured JSON file per article
- `scripts/import_pmc.py` — imports one PMC JATS XML record
- `scripts/sync_ajpc.py` — finds AJPC records in PMC, checks verified article-level reuse licenses, and rebuilds the site index

The library contains JATS-derived full text for eligible articles. CC BY articles use the HTML reader; CC BY-NC and CC BY-NC-ND articles retain their complete original JATS XML and use source-preserving HTML generated with NLM’s pinned JATS stylesheet. Original PDFs remain linked from PMC. It covers verified reusable articles available in PMC; it is not a complete publisher catalog, and newly published papers can appear on the publisher's site before they reach PMC.

## Preview locally

Browsers block local JSON requests when an HTML file is opened directly. Serve the folder through a local web server:

```bash
cd ajpc-native-reader
python -m http.server 8000
```

Then open:

```text
http://localhost:8000/
```

## Import all eligible AJPC articles

Install the reviewed source-rendering dependency first: `python -m pip install 'lxml==6.1.1'`.

NCBI asks automated clients to identify themselves with a contact email. Set it before running the synchronization:

```bash
export NCBI_EMAIL="your-email@journal.org"
python scripts/sync_ajpc.py --download-assets --keep-going
python scripts/build_article_pages.py
```

On Windows PowerShell:

```powershell
$env:NCBI_EMAIL="your-email@journal.org"
python scripts/sync_ajpc.py --download-assets --keep-going
python scripts/build_article_pages.py
```

The script paginates all PMC search results, downloads JATS XML through NCBI EFetch, checks each article’s license, and accepts CC BY, CC BY-NC, and CC BY-NC-ND versions 3.0 and 4.0 for the confirmed noncommercial use recorded in `config/site.json`. Other or unverified licenses are excluded and identified in the sync report. Noncommercial-licensed articles retain an exact copy of their original JATS XML and a complete HTML rendering generated with NLM’s pinned stylesheet. SHA-256 checks validate the stored XML and rendered HTML. A text-conservation check rejects missing body/back-matter passages. Figures and supplemental files use official versioned PMC Cloud URLs; original inline graphics missing there are restored from Europe PMC’s public supplementary-file archive, preserving credits and rights notices in the rendered work. Automated rewriting and reference-author enrichment are not applied to these sources. There is no default 1,000-record cap. `--limit N` explicitly limits a refresh; `--pmcid` refreshes selected records. Both retain unrelated existing entries.

E-utilities requests share one rate limiter, including PubMed reference enrichment. Transient errors, HTTP 429 responses, and incomplete downloads are retried with bounded backoff. Figure files come from the official versioned [PMC Cloud Service](https://pmc.ncbi.nlm.nih.gov/tools/cloud/), rather than scraped article pages. Image signatures are checked before files replace existing assets, and unchanged cloud ETags allow valid local figures to be reused.

Each batch is staged. Empty searches, incomplete pagination, failed article imports, or invalid figure downloads fail the job and preserve the published library. `--keep-going` collects additional failures before returning a nonzero status; it does not authorize publishing a partial batch. A confirmed license rejection removes an existing record only when the rest of the batch succeeds. Existing entries outside the search result are retained and listed in the report for review.

`sync-report.json` records the result, counts, failed PMCIDs, nonfatal reference-enrichment warnings, and records retained outside the search. The scheduled workflow saves it as a `pmc-sync-report` artifact for 14 days and summarizes it on the Actions run. Reference enrichment warnings do not block publication because the source JATS references remain available. Enable GitHub Actions failure notifications for this repository to receive failed-job alerts.

The current issue is the latest collection/print date that has arrived, using UTC dates. Forthcoming volumes remain searchable in the library. Online publication dates are stored separately and still determine article ordering.

Preserved articles render directly in the native AJPC reader with its typography, continuous page scrolling, and section navigation. The browser adopts an allowlisted copy of the archived HTML, scopes source IDs and classes, and resolves references and original media URLs. Source document styles and active content are not adopted. Publication metadata and notices remain available in a disclosure, and the sidebar links to unchanged XML, the original PDF, and standalone source HTML. Archived article files and their checksums are unchanged by reader presentation.

For browser coverage checks, serve this repository locally and open `tests/source-reader.browser.html`. It checks source isolation, internal links, media, MathML, tables, notices, and all preserved articles for missing source passages and navigation targets.

To repair corrupt local figures and backfill issue dates from PMC Cloud, on a working branch:

```bash
python scripts/repair_library.py --refresh-issue-dates
```

This maintenance command updates local files as it goes and returns failure if any repair fails. Review its output and Git diff before publishing. It does not generate podcasts, interviews, or video explainers.

Run the offline checks before publishing:

```bash
python -m pip install 'lxml==6.1.1'
python -m unittest discover -s tests -v
node --test tests/test_site.cjs
```

These checks also run on pull requests and pushes to `main`.

To import one article:

```bash
python scripts/import_pmc.py PMC13330701 --email your-email@journal.org --download-assets
```

An NCBI API key can be supplied through `NCBI_API_KEY` for a higher permitted request rate.

## Deployment

This is a static site after synchronization. It can be hosted on:

- the AJPC web server
- Netlify
- Vercel static hosting
- GitHub Pages
- Amazon S3 and CloudFront
- Cloudflare Pages

For a production journal site, run `sync_ajpc.py` on a schedule, commit or publish the updated `data/` and downloaded figure assets, and invalidate the site cache.

## Important publishing safeguards

1. Keep the license statement, DOI, PMCID, authors, and original citation visible on every article.
2. Do not import articles that are merely present in PMC but are not reusable under the required license.
3. Review figure and table credit lines for third-party material excluded from the article-level CC license.
4. Use the PubMed status checks for automated briefings and continue to review publisher notices; PubMed can lag corrections and retractions.
5. Article reuse licenses do not grant standalone publisher branding or endorsement rights. Preserve the original article notices and review separate website branding with the journal.

## Official technical references

Audio briefings are hosted in the [AJPC Briefings release](https://github.com/sxa582/ajpc/releases/tag/ajpc-briefings), with a dedicated [audio library](https://ajpcardio.com/briefings.html). To add a recording, [edit the release](https://github.com/sxa582/ajpc/releases/edit/ajpc-briefings), attach an individual MP3 named `PMC12345678.mp3` (using the article's real PMCID), and save. The hourly **Sync briefing release** workflow validates the file and links it to the paper. A newer upload replaces the preferred recording for that paper. See [upload and sync details](docs/automation.md#release-hosted-audio-briefings).

See [Website automations](docs/automation.md) for the ASPC job preview, podcast setup, budget limits, automatic publishing checks, and remaining activation requirements. Automated briefings use OpenAI writing and local Kokoro narration within the configured monthly allowance; eligible new papers use one writing request, then deterministic source-evidence, format, and audio checks; there is no separate AI fact-checking pass. Set the site's canonical base URL in `config/site.json` before moving to a different domain.

- PMC developer services: https://pmc.ncbi.nlm.nih.gov/tools/developers/
- NCBI EFetch documentation: https://www.ncbi.nlm.nih.gov/books/NBK25499/
- PMC copyright and reuse: https://pmc.ncbi.nlm.nih.gov/about/copyright/
- CC BY 4.0: https://creativecommons.org/licenses/by/4.0/

## Articles in Press and publisher RSS

The local [Articles in Press page](articles-in-press.html) lists **every record in the ScienceDirect RSS feed**, including assigned and forthcoming issues that may not yet be in PMC. It does not filter by PMCID or restrict the list to unassigned in-press papers. The publisher currently supplies 100 records; the feed is a rolling window, not the complete journal archive.

Titles, full author lists, publication dates and assigned volumes are rendered into the static HTML. The list works without JavaScript. Optional local search and progressive pages of 20 keep the full feed easy to browse on phones. Article-detail links go directly to ScienceDirect; the RSS list has no direct PDF links. No publisher PDFs or article bodies are copied.

The **Refresh AJPC RSS articles** GitHub Actions workflow runs every six hours and can be run manually. It fetches the feed on the runner, validates journal and article links, strips tracking parameters, deduplicates by publisher identifier, writes `data/in-press.json` and refreshes the marked section of `articles-in-press.html`. The existing publisher workflow requests a Pages rebuild after a successful refresh. No API key or browser RSS proxy is needed. An empty, malformed, unexpected or unavailable feed fails without replacing the published list. Monitor workflow failures and the visible list update date for staleness.

Run locally:

```bash
python -m unittest discover -s tests -p test_in_press.py -v
node --test tests/test_in_press.cjs
python scripts/sync_in_press.py
# Optional saved feed for repeatable offline checks:
python scripts/sync_in_press.py --feed-file /path/to/feed.xml
```

Keep the `<!-- ajpc-rss:start -->` and `<!-- ajpc-rss:end -->` markers in the Articles in Press page. Do not edit generated records by hand. Source metadata and ordering come from the publisher and may change as issues progress. Article access and any authentication are controlled by ScienceDirect.
