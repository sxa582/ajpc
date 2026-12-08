"""Generate a sitemap for the static pages and canonical article URLs."""
import json
from pathlib import Path
from urllib.parse import urlencode
from xml.sax.saxutils import escape


def write_sitemap(entries, project_root: Path):
    config_path = project_root / 'config/site.json'
    config = json.loads(config_path.read_text()) if config_path.exists() else {'baseUrl': 'https://sxa582.github.io/ajpc'}
    base = config['baseUrl'].rstrip('/')
    pages = ['', 'academy.html', 'briefings.html', 'videos.html', 'editorial-board.html', 'about.html', 'aspc-abstracts.html']
    urls = [base + '/' + page for page in pages]
    for index in sorted((project_root / 'data/aspc').glob('*/index.json')):
        abstracts = json.loads(index.read_text(encoding='utf-8'))
        urls.extend(base + '/' + abstract['url'] for abstract in abstracts)
    urls.extend(base + '/article.html?' + urlencode({'pmcid': entry['pmcid']}) for entry in entries)
    content = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    content += ''.join(f'  <url><loc>{escape(url)}</loc></url>\n' for url in urls)
    content += '</urlset>\n'
    (project_root / 'sitemap.xml').write_text(content, encoding='utf-8')
    (project_root / 'robots.txt').write_text(f'User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n', encoding='utf-8')
