import unittest
from pathlib import Path
from html.parser import HTMLParser

ROOT = Path(__file__).resolve().parents[1]

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.links.append(dict(attrs))

class PressNavigationTests(unittest.TestCase):
    def test_every_page_and_generation_template_has_local_press_navigation(self):
        pages = list(ROOT.glob('*.html')) + list((ROOT / 'templates').glob('*.html'))
        self.assertGreater(len(pages), 10)
        for page in pages:
            with self.subTest(page=page.name):
                source = page.read_text(encoding='utf-8')
                self.assertNotIn('href="https://www.sciencedirect.com/journal/american-journal-of-preventive-cardiology/articles-in-press"', source)
                self.assertIn('href="articles-in-press.html"', source)
                self.assertNotIn('href="articles-in-press.html" target="_blank"', source)
                self.assertIn('assets/navigation.js?v=press-links-2', source)

    def test_video_explainers_link_works_without_javascript(self):
        source = (ROOT / 'videos.html').read_text(encoding='utf-8')
        self.assertIn('href="articles-in-press.html">Articles in Press</a>', source)

if __name__ == '__main__':
    unittest.main()
