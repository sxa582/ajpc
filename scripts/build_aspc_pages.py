"""Rebuild native congress abstract pages from the checked source import."""
import html
import json
from pathlib import Path
from urllib.parse import urljoin
from share_links import populate_sharing

ROOT = Path(__file__).resolve().parents[1]


def build(root=ROOT):
    data_dir = root / 'data/aspc/2025'
    entries = json.loads((data_dir / 'index.json').read_text(encoding='utf-8'))
    template = (root / 'templates/aspc-abstract.html').read_text(encoding='utf-8')
    base = json.loads((root / 'config/site.json').read_text())['baseUrl'].rstrip('/') + '/'
    destination = root / 'aspc/2025'
    destination.mkdir(parents=True, exist_ok=True)
    for index, entry in enumerate(entries):
        record = json.loads((data_dir / (entry['id'] + '.json')).read_text(encoding='utf-8'))
        nearby = []
        if index:
            previous = entries[index - 1]
            nearby.append(f'<a href="{previous["id"]}.html" rel="prev">← {previous["number"]}</a>')
        nearby.append('<a href="../../aspc-abstracts.html">All congress abstracts</a>')
        if index + 1 < len(entries):
            following = entries[index + 1]
            nearby.append(f'<a href="{following["id"]}.html" rel="next">{following["number"]} →</a>')
        values = {'TITLE': html.escape(record['title']), 'NUMBER': html.escape(record['number']),
                  'TYPE': html.escape(record['type']), 'CONTENT': record['html'],
                  'AREA': html.escape(record['therapeuticArea'] or 'Not specified'),
                  'CANONICAL': html.escape(urljoin(base, record['url']), quote=True),
                  'PAGING': ''.join(nearby)}
        result = template
        for key, value in values.items():
            result = result.replace('{{' + key + '}}', value)
        result = populate_sharing(result, record['title'], urljoin(base, record['url']))
        (destination / (entry['id'] + '.html')).write_text(result, encoding='utf-8')
    print(f'Built {len(entries)} native ASPC abstract pages')


if __name__ == '__main__':
    build()
