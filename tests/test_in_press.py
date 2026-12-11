import importlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
rss = importlib.import_module('sync_in_press')


def item(pii='S2666667726011992', title='A synthetic title', authors='Ana Test, Ben Example', date='Available online 11 December 2026', source=rss.JOURNAL):
    return f'''<item><title><![CDATA[{title}]]></title><description><![CDATA[<p>Publication date: {date}</p><p><b>Source:</b> {source}</p><p>Author(s): {authors}</p>]]></description><link>https://www.sciencedirect.com/science/article/pii/{pii}?dgcid=rss_sd_all</link></item>'''


def feed(*items):
    return ('<rss><channel><title>ScienceDirect Publication: ' + rss.JOURNAL + '</title><lastBuildDate>Fri, 11 Dec 2026 09:00:00 GMT</lastBuildDate>' + ''.join(items) + '</channel></rss>').encode()


class RSSTests(unittest.TestCase):
    def test_includes_issue_assigned_and_forthcoming_articles_without_pmc(self):
        payload = rss.parse_feed(feed(
            item(),
            item(pii='S2666667726011980', source=rss.JOURNAL + ', Volume 31', date='January 2027'),
            item(pii='S2666667726011979', source=rss.JOURNAL + ', Volume 30', date='December 2026'),
        ))
        self.assertEqual(len(payload['articles']), 3)
        self.assertEqual([a['volume'] for a in payload['articles']], ['', '31', '30'])
        self.assertEqual(payload['articles'][0]['authors'], ['Ana Test', 'Ben Example'])
        self.assertNotIn('pmcid', payload['articles'][0])

    def test_preserves_feed_order_and_deduplicates_pii(self):
        payload = rss.parse_feed(feed(item(), item(), item(pii='S2666667726011980')))
        self.assertEqual([a['pii'] for a in payload['articles']], ['S2666667726011992', 'S2666667726011980'])

    def test_full_authors_unicode_dates_and_titles_are_preserved(self):
        article = rss.parse_feed(feed(item(title='Risk &amp; care', authors='Jürgen Test, Nóra Example')) )['articles'][0]
        self.assertEqual(article['title'], 'Risk & care')
        self.assertEqual(article['authors'], ['Jürgen Test', 'Nóra Example'])
        self.assertEqual(article['publicationDate'], 'Available online 11 December 2026')

    def test_no_one_hundred_record_or_in_press_only_filter(self):
        entries = [item(pii=f'S26666677{i:08d}', source=rss.JOURNAL + ', Volume 31', date='January 2027') for i in range(125)]
        self.assertEqual(len(rss.parse_feed(feed(*entries))['articles']), 125)

    def test_strips_tracking_and_keeps_publisher_article_link(self):
        article = rss.parse_feed(feed(item()))['articles'][0]
        self.assertNotIn('dgcid', article['articleUrl'])
        self.assertNotIn('pdfUrl', article)
        self.assertEqual(rss.article_links(article['articleUrl'] + '#fragment')[0], article['pii'])

    def test_rejects_external_insecure_and_wrong_journal_article_urls(self):
        for url in ['http://www.sciencedirect.com/science/article/pii/S2666667726011992', 'https://evil.test/science/article/pii/S2666667726011992', 'https://www.sciencedirect.com@evil.test/science/article/pii/S2666667726011992', 'https://www.sciencedirect.com/science/article/pii/S1234567726011992', 'https://www.sciencedirect.com:444/science/article/pii/S2666667726011992', 'javascript:alert(1)']:
            with self.subTest(url=url), self.assertRaises(ValueError):
                rss.article_links(url)

    def test_rejects_empty_malformed_incomplete_wrong_journal_and_entity_feeds(self):
        for raw in [b'', b'<html>unavailable</html>', feed(), feed(item(authors='')), feed(item(source='Another journal')), b'<!DOCTYPE x [<!ENTITY a "expanded">]><rss/>', b' ' * (rss.MAX_BYTES + 1)]:
            with self.subTest(length=len(raw)), self.assertRaises(ValueError):
                rss.parse_feed(raw)

    def test_dc_creators_are_kept_as_complete_author_names(self):
        xml = feed(item()).replace(b'</item>', b'<dc:creator xmlns:dc="http://purl.org/dc/elements/1.1/">Test, Ana</dc:creator></item>')
        self.assertEqual(rss.parse_feed(xml)['articles'][0]['authors'], ['Test, Ana'])

    def test_render_escapes_all_untrusted_metadata_and_embeds_full_list(self):
        payload = rss.parse_feed(feed(item(title='<img src=x onerror=alert(1)>Safe &amp; sound', authors='A &amp; B, C &lt; D')))
        payload['generatedAt'] = '2026-12-11T10:00:00+00:00'
        rendered = rss.render_section(payload)
        self.assertNotIn('<img', rendered)
        self.assertIn('Safe &amp; sound', rendered)
        self.assertIn('A &amp; B, C &lt; D', rendered)
        self.assertIn('target="_blank" rel="noopener noreferrer"', rendered)
        self.assertIn('id="rss-search"', rendered)
        self.assertEqual(rendered.count('class="rss-article"'), 1)

    def test_refresh_is_repeatable_and_failed_refresh_preserves_both_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            page = root / 'articles-in-press.html'
            page.write_text('<main>' + rss.START + 'old' + rss.END + '</main>', encoding='utf-8')
            rss.refresh(root, feed(item()))
            data = root / 'data/in-press.json'
            first_page, first_data = page.read_bytes(), data.read_bytes()
            rss.refresh(root, feed(item()).replace(b'09:00:00', b'10:00:00'))
            self.assertEqual(page.read_bytes(), first_page)
            self.assertEqual(data.read_bytes(), first_data)
            with self.assertRaises(ValueError):
                rss.refresh(root, feed(item(authors='')))
            self.assertEqual(page.read_bytes(), first_page)
            self.assertEqual(data.read_bytes(), first_data)
            self.assertEqual(json.loads(first_data)['articles'][0]['title'], 'A synthetic title')

    def test_missing_markers_fail_without_writing_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'articles-in-press.html').write_text('Unrelated content', encoding='utf-8')
            with self.assertRaises(ValueError):
                rss.refresh(root, feed(item()))
            self.assertFalse((root / 'data/in-press.json').exists())

    def test_network_failure_does_not_rewrite_published_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            page = root / 'articles-in-press.html'
            page.write_text(rss.START + 'published' + rss.END, encoding='utf-8')
            with patch.object(sys, 'argv', ['sync_in_press.py', '--project-root', str(root)]), patch.object(rss, 'fetch_feed', side_effect=OSError('offline')):
                self.assertEqual(rss.main(), 1)
            self.assertIn('published', page.read_text(encoding='utf-8'))


class SiteIntegrationTests(unittest.TestCase):
    def test_generated_html_contains_every_feed_record_without_javascript(self):
        root = Path(__file__).resolve().parents[1]
        payload = json.loads((root / 'data/in-press.json').read_text(encoding='utf-8'))
        page = (root / 'articles-in-press.html').read_text(encoding='utf-8')
        self.assertEqual(page.count('class="rss-article"'), len(payload['articles']))
        for article in payload['articles']:
            self.assertIn(rss.html.escape(article['title']), page)
            self.assertIn(rss.html.escape(', '.join(article['authors'])), page)
            self.assertIn(rss.html.escape(article['articleUrl'], quote=True), page)
        self.assertNotIn('/pdfft?', page)
        self.assertNotIn('Full text PDF', page)
        self.assertNotIn('class="rss-article" hidden', page)
        self.assertIn('id="rss-heading"', page)

    def test_homepage_and_local_page_navigation_stay_on_site(self):
        root = Path(__file__).resolve().parents[1]
        home = (root / 'index.html').read_text(encoding='utf-8')
        page = (root / 'articles-in-press.html').read_text(encoding='utf-8')
        self.assertIn('href="articles-in-press.html">Articles in Press', home)
        self.assertIn('class="editorial-panel press-panel" href="articles-in-press.html"', home)
        self.assertIn('href="articles-in-press.html" aria-current="page"', page)
        self.assertIn('href="index.html#current-issue"', page)
        self.assertIn('href="index.html#library"', page)
        self.assertIn('href="https://sxa582.github.io/ajpc/articles-in-press.html"', page)
        self.assertNotIn('assets/site.js', page)

    def test_page_styles_scripts_and_scheduled_publishing_are_wired(self):
        root = Path(__file__).resolve().parents[1]
        page = (root / 'articles-in-press.html').read_text(encoding='utf-8')
        for asset in ('assets/in-press.css', 'assets/in-press.js', 'assets/navigation.js'):
            self.assertTrue((root / asset).exists())
            self.assertIn(asset + ('?v=press-links-2' if asset == 'assets/navigation.js' else '?v=rss-1'), page)
        workflow = (root / '.github/workflows/sync-in-press.yml').read_text(encoding='utf-8')
        publisher = (root / '.github/workflows/publish-site.yml').read_text(encoding='utf-8')
        self.assertIn("cron: '23 */6 * * *'", workflow)
        self.assertIn('git add data/in-press.json articles-in-press.html', workflow)
        self.assertIn('      - Refresh AJPC RSS articles', publisher)


if __name__ == '__main__':
    unittest.main()
