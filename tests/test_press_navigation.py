import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class PressNavigationTests(unittest.TestCase):
    def test_every_page_and_generation_template_has_local_press_navigation(self):
        pages = list(ROOT.glob('*.html')) + list((ROOT / 'templates').glob('*.html')) + list((ROOT / 'aspc').rglob('*.html'))
        self.assertGreater(len(pages), 10)
        for page in pages:
            with self.subTest(page=page.name):
                source = page.read_text(encoding='utf-8')
                self.assertNotIn('href="https://www.sciencedirect.com/journal/american-journal-of-preventive-cardiology/articles-in-press"', source)
                destination = '../../articles-in-press.html' if page.is_relative_to(ROOT / 'aspc') or page.parent.name == 'templates' else 'articles-in-press.html'
                self.assertIn('href="' + destination + '"', source)
                self.assertNotIn('href="articles-in-press.html" target="_blank"', source)
                self.assertIn('assets/navigation.js?v=press-links-2', source)

    def test_research_explainers_link_works_without_javascript(self):
        source = (ROOT / 'videos.html').read_text(encoding='utf-8')
        self.assertIn('href="articles-in-press.html">Articles in Press</a>', source)

    def test_research_explainer_branding_in_primary_public_pages(self):
        pages = [page for page in ROOT.glob('*.html')
                 if page.name != 'article.html' and not page.name.startswith('article-PMC')]
        # The generated article/abstract pages retain their exact template HTML.
        # Shared navigation adds the branding on load; the node test covers this.
        for page in pages:
            with self.subTest(page=page.name):
                source = page.read_text(encoding='utf-8')
                self.assertRegex(source, r'href="(?:\.\./)*videos\.html"[^>]*>Research Explainers</a>')
                self.assertNotRegex(source, r'href="(?:\.\./)*videos\.html"[^>]*>Video [Ee]xplainers</a>')
        source = (ROOT / 'videos.html').read_text(encoding='utf-8')
        self.assertIn('<h1>AJPC Research Explainers</h1>', source)
        self.assertIn('engaging, AI-assisted educational videos', source)
        self.assertIn('complement, not replace, the original peer-reviewed publications', source)
        self.assertIn('potential clinical implications', source)

    def test_ajpc_briefing_branding_in_primary_public_pages(self):
        pages = [page for page in ROOT.glob('*.html')
                 if page.name != 'article.html' and not page.name.startswith('article-PMC')]
        for page in pages:
            with self.subTest(page=page.name):
                source = page.read_text(encoding='utf-8')
                self.assertRegex(source, r'href="(?:\.\./)*briefings\.html"[^>]*>AJPC Briefing</a>')
                self.assertNotRegex(source, r'href="(?:\.\./)*briefings\.html"[^>]*>Audio [Bb]riefings</a>')
        source = (ROOT / 'briefings.html').read_text(encoding='utf-8')
        self.assertIn('<title>AJPC Briefing</title>', source)
        self.assertIn('<h1>AJPC Briefing</h1>', source)
        self.assertIn('https://ajpcardio.com/briefings.html', source)

if __name__ == '__main__':
    unittest.main()
