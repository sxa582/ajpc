# Website automations

All website updates are published from Git commits. The three publishing workflows share a concurrency group so that scheduled jobs do not push over one another.

## Paper synchronization

`Sync AJPC articles from PMC` runs daily and can be dispatched manually. It paginates the PMC journal query, imports articles under verified CC BY, CC BY-NC, and CC BY-NC-ND licenses for this noncommercial site, validates downloaded figures and original PDFs, and stages the whole batch before publication. Failures preserve the published batch and produce a JSON report and Actions summary.

CC BY-NC and CC BY-NC-ND articles retain their original PDF files unchanged, with source links, copyright notices, and license-specific reuse text. Their public JSON contains metadata and the source abstract rather than a reworked body. The sync report includes license counts and individual exclusions. `config/site.json` records the owner’s confirmation that this site is noncommercial.

The current issue uses collection/print dates, not the highest volume number. The library retains forthcoming papers and supports full author, abstract, DOI, PMCID, volume, year, and audio searches.

## ASPC jobs

`Refresh ASPC job previews` refreshes up to six titles, employers, locations, and source links daily from the public ASPC Career Center. It does not copy full descriptions, application forms, applicant data, logos, or tracking scripts. Applications stay on ASPC.

The career board sends `X-Frame-Options: sameorigin` and CSP `frame-ancestors 'self'`, so embedding its full page on AJPC is blocked. The current implementation parses public job-card markup. An official feed/API or branded widget supplied by ASPC/Momentive would be a more stable replacement for this adapter.

The preview shows its last checked date and disappears after three days without a successful refresh. A source failure preserves the stored data; it does not publish an empty or malformed response. The direct career-center links remain available.

## Automatic summaries and podcasts

The pipeline is implemented but **disabled by default**. It makes no paid calls in this state. It is separate from the AI Voice Generator chat plugin: a GitHub Actions runner cannot invoke that personal chat connection as its unattended narrator.

The workflow runs after a successful PMC synchronization on `main`, or through manual dispatch. Only newly indexed CC BY articles are automatic-briefing candidates. CC BY-NC and CC BY-NC-ND sources are blocked both before reserving a budget and immediately before a paid generation request; their full-text reproduction does not imply permission for automated adaptations. Existing library records are baselined to avoid an unexpected 230-paper backfill. A manual dispatch can request one PMCID within the same limits.

Before enabling:

1. Add an `OPENAI_API_KEY` repository Actions secret. Never put it in a JavaScript file, commit, issue, or chat. The existing `NCBI_EMAIL` secret is also required; `NCBI_API_KEY` is optional.
2. Set a positive `monthlyBudgetUsd` in `config/podcasts.json`, choose `maxEpisodesPerMonth`, and confirm the narrator voice. The current default is `marin`.
3. Set `enabled` to `true` in that configuration only when ready for paid generation and automatic publication.
4. Run one explicitly selected PMCID as a smoke test. Listen to that episode and inspect its transcript, claims, source quotes, and publication-status check before relying on the unattended workflow.

The current implementation uses `gpt-6.1-terra` for writing and an independent factual check, plus `gpt-realtime-2.1-mini` for narration. The older Speech API TTS models are scheduled to shut down on January 6, 2027, so this integration uses the supported Realtime workflow. The models are deliberately constrained in configuration until request limits, pricing reservations, and compatibility have been reviewed for a replacement.

### Publication checks

- Verify the original PMID in PubMed. Corrections, updates, retractions, and expressions of concern block automatic generation and require editorial review.
- Use the complete local article source within the reviewed input-size bound. Longer sources are skipped for manual review, not silently truncated.
- Require a short summary, limitations, a 200–420 word narration script, and 3–8 claims with exact evidence quotes from named source sections.
- Run a separate model request to check the entire summary and script against the source. Any reported issue blocks publication.
- Require spoken numbers, units, and comparisons in the narration script. Generate narration and require its normalized transcript to match the checked script exactly. Changed words, negations, signs, percentages, or thresholds fail this check.
- Validate audio conversion, publish the text transcript, disclose the AI voice, and retain a stable source fingerprint. The reader hides automated summaries/audio when the source fingerprint changes.

These are automated checks, not a guarantee of scientific accuracy or complete detection of new publisher notices. The original paper remains authoritative. Routine editorial spot checks are still useful, especially after changing models, prompts, or voices. PubMed can lag publisher notices.

### Limits and failure handling

At most two episodes are attempted per run. Each attempt reserves $1 against the configured monthly budget **before** any paid request. The reservation is committed and pushed to `main` first. Reservations are conservative usage allowances, not a representation of the actual invoice; provider rates and account settings still determine real charges. Request/source/duration bounds constrain the reviewed default models, and the configuration requires a pricing review at least every 90 days.

Failed attempts keep their reservation and are not retried automatically for the same source fingerprint. This avoids duplicate paid requests after an ambiguous network failure. Inspect the workflow before deliberately clearing/retrying a failed reservation. A failure before narration or publication does not create a public episode. Valid independent episodes in a batch may publish even if a different episode fails.

The state ledger stores operational attempt IDs, source fingerprints, and conservative reservations in the repository. API credentials remain only in Actions secrets. Project usage controls can provide another layer of protection; do not treat an estimated reservation ledger as an exact billing meter.

### Verification status

Offline budget, duplicate, source-evidence, publication-status, fingerprint, narration-consistency, and website integration checks are included in CI. No paid end-to-end episode was generated during this change because no API key or budget was supplied. A real provider smoke test remains an activation requirement.

Official references:

- [OpenAI model catalog](https://developers.openai.com/api/docs/models)
- [Realtime conversations](https://developers.openai.com/api/docs/guides/realtime-conversations)
- [Text-to-speech migration notice](https://developers.openai.com/api/docs/guides/text-to-speech)
- [PubMed correction and retraction links](https://www.nlm.nih.gov/bsd/policy/errata.html)
