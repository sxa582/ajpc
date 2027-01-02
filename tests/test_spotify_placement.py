import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHOW = 'https://open.spotify.com/show/70HFbYcNC9AuOmeEn2eMsL'
EMBED = 'https://open.spotify.com/embed/show/70HFbYcNC9AuOmeEn2eMsL'


class SpotifyPlacementTests(unittest.TestCase):
    def test_spotify_link_in_homepage_briefing_panel(self):
        source = (ROOT / 'index.html').read_text(encoding='utf-8')
        panel = source.split('aria-labelledby="briefingTitle">', 1)[1].split('</section>', 1)[0]
        self.assertIn(f'href="{SHOW}"', panel)
        self.assertIn('Listen on Spotify', panel)
        self.assertNotIn(EMBED, source)
        self.assertIn('href="briefings.html">Browse all briefings', panel)

    def test_briefing_page_has_prominent_spotify_button_next_to_title(self):
        source = (ROOT / 'briefings.html').read_text(encoding='utf-8')
        heading = source.split('class="briefings-hero-heading">', 1)[1].split('</div>', 1)[0]
        self.assertIn('<h1>AJPC Briefing</h1>', heading)
        self.assertIn('class="btn spotify-listen"', heading)
        self.assertIn(f'href="{SHOW}"', heading)
        self.assertIn('Listen on Spotify', heading)
        self.assertEqual(source.count(f'href="{SHOW}"'), 1)

    def test_briefing_page_keeps_rss_and_has_official_lazy_embed(self):
        source = (ROOT / 'briefings.html').read_text(encoding='utf-8')
        self.assertIn(f'href="{SHOW}"', source)
        self.assertIn('href="podcast.xml">Subscribe to AJPC Briefing via RSS', source)
        self.assertIn(f'src="{EMBED}"', source)
        self.assertIn('title="AJPC Briefing podcast player on Spotify"', source)
        self.assertIn('loading="lazy"', source)
        self.assertNotIn('autoplay=1', source)
        self.assertIn('id="briefingList"', source)


if __name__ == '__main__':
    unittest.main()
