"""Build shareable article pages with source-derived metadata in their initial HTML.

The native reader and preserved source documents remain the content authority.
No network requests or generated scientific summaries are used by this builder.
"""
import html
import json
import re
from pathlib import Path
from share_links import populate_sharing

ROOT = Path(__file__).resolve().parents[1]


def page_name(pmcid):
    if not re.fullmatch(r'PMC\d+', pmcid):
        raise ValueError('Invalid article identifier')
    return f'article-{pmcid}.html'


def abstract_text(article):
    from lxml import html as H
    paragraphs = []
    for item in article.get('abstract', []):
        if isinstance(item, dict) and item.get('text'):
            paragraphs.append(item['text'])
        else:
            text = item.get('html') or '' if isinstance(item, dict) else str(item)
            paragraphs.append(H.fragment_fromstring(text, create_parent='div').text_content() if '<' in text else text)
    return re.sub(r'\s+', ' ', ' '.join(paragraphs)).strip()


def pdf_url(article):
    version = article.get('pmcidVersion', '')
    return f'https://pmc-oa-opendata.s3.amazonaws.com/{version}/{version}.pdf' if re.fullmatch(r'PMC\d+\.\d+', version) else ''


def metadata(article, base):
    title = article['title']
    abstract = abstract_text(article)
    description = abstract or f"{article.get('articleType') or 'Article'} in {article.get('journal') or 'American Journal of Preventive Cardiology'}."
    if len(description) > 280:
        description = description[:277].rsplit(' ', 1)[0] + '…'
    url = base.rstrip('/') + '/' + page_name(article['pmcid'])
    escape = lambda text: html.escape(str(text), quote=True)
    tags = [f'<title>{escape(title)} | AJPC</title>',
            f'<meta name="description" content="{escape(description)}" />',
            f'<link rel="canonical" href="{escape(url)}" />']
    properties = {'og:title': title, 'og:description': description, 'og:type': 'article',
                  'og:url': url, 'og:site_name': 'American Journal of Preventive Cardiology',
                  'og:image': base.rstrip('/') + '/assets/ajpc-logo-full.png',
                  'og:image:alt': 'American Journal of Preventive Cardiology',
                  'og:image:width': '2000', 'og:image:height': '388'}
    if article.get('published'):
        properties['article:published_time'] = article['published']
    tags += [f'<meta property="{key}" content="{escape(value)}" />' for key, value in properties.items()]
    names = {'twitter:card': 'summary_large_image', 'twitter:title': title,
             'twitter:description': description, 'twitter:image': properties['og:image'],
             'twitter:image:alt': properties['og:image:alt'],
             'citation_title': title, 'citation_journal_title': article.get('journal', ''),
             'citation_publication_date': article.get('published', ''), 'citation_doi': article.get('doi', ''),
             'citation_volume': article.get('volume', ''), 'citation_issue': article.get('issue', ''),
             'citation_firstpage': article.get('articleNumber', ''), 'citation_abstract_html_url': url}
    pdf = pdf_url(article)
    if pdf.startswith('https://'):
        names['citation_pdf_url'] = pdf
    tags += [f'<meta name="{key}" content="{escape(value)}" />' for key, value in names.items() if value]
    authors = [author.get('display') or ' '.join(filter(None, [author.get('given'), author.get('surname')])) for author in article.get('authors', [])]
    tags += [f'<meta name="citation_author" content="{escape(name)}" />' for name in authors if name]
    structured = {'@context': 'https://schema.org', '@type': 'ScholarlyArticle', 'headline': title,
                  'url': url, 'mainEntityOfPage': url, 'identifier': article.get('doi') or article['pmcid'],
                  'isPartOf': {'@type': 'Periodical', 'name': article.get('journal', 'American Journal of Preventive Cardiology')},
                  'author': [{'@type': 'Person', 'name': name} for name in authors if name]}
    if abstract:
        structured['abstract'] = abstract
    if article.get('published'):
        structured['datePublished'] = article['published']
    if article.get('licenseUrl'):
        structured['license'] = article['licenseUrl']
    # Escape HTML-significant characters even inside JSON-LD script text.
    data = json.dumps(structured, ensure_ascii=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
    tags.append('<script type="application/ld+json">' + data + '</script>')
    return '\n  '.join(tags), abstract


def build(root=ROOT, entries=None):
    template = (root / 'article.html').read_text(encoding='utf-8')
    base = json.loads((root / 'config/site.json').read_text(encoding='utf-8'))['baseUrl']
    if entries is None:
        entries = json.loads((root / 'data/articles.json').read_text(encoding='utf-8'))['articles']
    if not entries:
        raise ValueError('Refusing to publish an empty article collection')
    ids = [entry['pmcid'] for entry in entries]
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate article identifiers')
    created = set()
    for entry in entries:
        pmcid = entry['pmcid']
        page_name(pmcid)
        path = root / 'data/articles' / f'{pmcid}.json'
        article = json.loads(path.read_text(encoding='utf-8'))
        head, abstract = metadata(article, base)
        result = re.sub(r'^[ \t]*<(?:title\b[^>]*>.*?</title|meta\b[^>]*(?:name="description"|property="og:[^"]+")[^>]*|link\b[^>]*rel="canonical"[^>]*)>[ \t]*\n', '', template, flags=re.M)
        result = result.replace('</head>', '  ' + head + '\n</head>')
        result = result.replace('data-page="article"', f'data-page="article" data-pmcid="{pmcid}"')
        result = populate_sharing(result, article['title'], base.rstrip('/') + '/' + page_name(pmcid))
        pdf = pdf_url(article)
        if pdf:
            result = re.sub(r'(<a id="pdfLink"[^>]*?)href="[^"]*"([^>]*?) hidden>',
                            lambda m: m[1] + f'href="{html.escape(pdf, quote=True)}"' + m[2] + '>', result)
        authors = ', '.join(author.get('display') or ' '.join(filter(None, [author.get('given'), author.get('surname')])) for author in article.get('authors', []))
        credit = ' · '.join(str(article[key]) for key in ('journal', 'published', 'volume', 'doi') if article.get(key))
        rights = html.escape(' '.join(filter(None, [article.get('license'), article.get('copyright')])))
        license_url = article.get('licenseUrl', '')
        if license_url.startswith('https://'):
            rights += f' <a href="{html.escape(license_url, quote=True)}">Source license</a>'
        fallback = (f'<div class="container loading-reader"><article><h1>{html.escape(article["title"])}</h1>'
                    + f'<p>{html.escape(authors)}</p><p>{html.escape(credit)}</p><p>{rights}</p>'
                    + (f'<h2>Abstract</h2><p>{html.escape(abstract)}</p>' if abstract else '')
                    + f'<p><a href="https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/">Read the original article on PubMed Central</a></p>'
                    + '<p>Loading the full article reader…</p></article></div>')
        result = re.sub(r'(<main id="readerRoot">).*?(</main>)', lambda m: m[1] + fallback + m[2], result, flags=re.S)
        name = page_name(pmcid)
        (root / name).write_text(result, encoding='utf-8')
        created.add(name)
    # Retire only pages belonging to this builder when an article leaves the index.
    for path in root.glob('article-PMC*.html'):
        if re.fullmatch(r'article-PMC\d+\.html', path.name) and path.name not in created:
            path.unlink()
    print(f'Built {len(created)} article preview pages')


if __name__ == '__main__':
    build()
