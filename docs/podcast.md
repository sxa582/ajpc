# AJPC Briefing podcast

The public feed is https://ajpcardio.com/podcast.xml and the 3000 × 3000 JPEG cover is hosted on the same site. The existing article audio library is unchanged. The feed is generated only from current, validated release-hosted recordings with exact source hashes and the site's recorded reuse permission; it makes no AI calls or new audio files.

## Immediate publication

The initial launch released 12 episodes. The current `releaseMode` in `config/podcast-feed.json` is `immediate`: every successful publishing run adds all eligible, previously unpublished recordings that pass public streaming validation, without a daily or weekly release cap. The workflow runs after successful briefing generation, PMC sync and briefing-release sync, on relevant main-branch changes, and twice daily as a fallback. The existing publication ledger prevents duplicates and preserves episode numbers and dates. Failed streaming checks are skipped and retried on future runs; stale or unavailable recordings remain excluded. New and current issue research is prioritized. Each episode links to the original paper, credits its authors, and identifies AI-assisted narration where recorded. Source dates and licenses are not changed. The legacy scheduled mode is retained only as an explicit configuration option.

The podcast feed and durable release ledger are committed together. Stable GUIDs and publication timestamps survive subsequent updates. An unavailable or stale source is omitted from the feed but retains its ledger entry. Podcast apps may cache episodes, and YouTube RSS ingestion does not automatically replace previously uploaded audio or remove an already uploaded video. If an episode must be withdrawn from an external directory, review and remove it there as appropriate.

The workflow checks a public HTTP HEAD and two-byte range request before adding any new recording; GitHub's signed release redirect is followed without publishing the ephemeral URL. Stable release asset URLs are used as enclosures. The feed uses existing audio bytes, duration and source fingerprints, and includes available generated transcripts.

## Register the show

1. Wait for the Publish AJPC podcast feed workflow and GitHub Pages deployment to succeed, then open the feed in a podcast app and play multiple episodes.
2. Sign in to Apple Podcasts Connect and submit an existing RSS feed: https://podcastsconnect.apple.com/
3. Sign in to Spotify for Creators and add a show hosted somewhere else: https://creators.spotify.com/
4. In YouTube Studio, select Create, New podcast, Submit RSS feed and choose the desired episodes: https://studio.youtube.com/
5. Complete each account's ownership verification and review. The email configured in config/podcast-feed.json is publicly visible in the RSS feed and may be changed later. Enter new platform directory URLs on the site only after the shows are publicly listed.

The subscription link appears on the audio library only after the RSS file is available. Dedicated hosting can be evaluated if direct release assets no longer meet platform streaming or analytics needs. No new AI cost or separate podcast hosting subscription is required for this implementation.
