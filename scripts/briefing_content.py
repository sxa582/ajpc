"""Stable source fingerprints and deterministic checks for article briefings."""
import hashlib
import html
import json
import re
import unicodedata
from pathlib import Path
import xml.etree.ElementTree as ET

LEGACY_DISCLOSURE = 'This is an AI-generated AJPC article briefing. It is for education, not personal medical advice.'
DISCLOSURE = 'This briefing is for education, not personal medical advice.'
SCRIPT_FORMAT = 'ajpc-kokoro-v1'
OPENING = 'Welcome to AJPC Briefing, from the American Journal of Preventive Cardiology.'
CLOSING = 'Thank you for listening to AJPC Briefing.'


def plain(value):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', str(value or '')))).strip()


def article_source(article):
    sections = []
    abstract = ' '.join(plain(item.get('html') or item.get('text')) for item in article.get('abstract', []) if isinstance(item, dict))
    if abstract:
        sections.append({'id': 'abstract', 'title': 'Abstract', 'text': abstract})
    for index, section in enumerate(article.get('sections', []), 1):
        parts = []
        for block in section.get('blocks', []):
            if block.get('type') == 'list':
                parts.extend(plain(item) for item in block.get('items', []))
            else:
                parts.append(plain(block.get('html') or block.get('text') or block.get('caption')))
        value = ' '.join(part for part in parts if part)
        if value:
            sections.append({'id': f'section-{index}', 'title': section.get('title', ''), 'text': value})
    source = {'pmcid': article['pmcid'], 'doi': article.get('doi', ''), 'title': article.get('title', ''),
              'articleType': article.get('articleType', ''), 'published': article.get('published', ''), 'sections': sections}
    if article.get('sourceXmlSha256'):
        source['sourceXmlSha256'] = article['sourceXmlSha256']
    return source


def fingerprint(article):
    return hashlib.sha256(json.dumps(article_source(article), ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def generation_source(article, root=None):
    # Add attribution to the writing input without changing published source hashes.
    source = article_source(article)
    if article.get('fullTextFormat') == 'source-html':
        # Read the complete preserved source without changing article data or its hash.
        root = Path(root) if root else Path(__file__).resolve().parents[1]
        expected = f'data/sources/{article["pmcid"]}.xml'
        if not re.fullmatch(r'data/sources/PMC\d+\.xml', expected) or article.get('sourceXml') != expected:
            raise ValueError('Invalid preserved source path')
        raw = (root / expected).read_bytes()
        if hashlib.sha256(raw).hexdigest() != article.get('sourceXmlSha256'):
            raise ValueError('Preserved source checksum differs from article metadata')
        if b'<!ENTITY' in raw.upper():
            raise ValueError('Source entity declarations are not supported')
        document = ET.fromstring(raw)
        nodes = [document] if document.tag == 'article' else document.findall('./article')
        if len(nodes) != 1:
            raise ValueError('The preserved source must contain one article')
        node = nodes[0]
        identifier = node.findtext('./front/article-meta/article-id[@pub-id-type="pmcid"]', '') or node.findtext('./front/article-meta/article-id[@pub-id-type="pmc"]', '')
        if identifier.removeprefix('PMC') != article['pmcid'].removeprefix('PMC'):
            raise ValueError('The preserved source belongs to another article')
        source['sections'] = []
        def text_of(element):
            return re.sub(r'\s+', ' ', ' '.join(element.itertext())).strip()
        abstracts = node.findall('./front/article-meta/abstract')
        if abstracts:
            source['sections'].append({'id':'abstract', 'title':'Abstract', 'text':' '.join(text_of(item) for item in abstracts)})
        body = node.find('./body')
        if body is not None:
            for index, section in enumerate(body, 1):
                value = text_of(section)
                if value:
                    source['sections'].append({'id':f'source-body-{index}', 'title':section.findtext('./title', 'Article body'), 'text':value})
    source['authors'] = [author.get('display') or ' '.join(filter(None, (author.get('given'), author.get('surname'))))
                         for author in article.get('authors', [])]
    source['authors'] = [name for name in source['authors'] if name.strip()]
    return source


def normalized_words(value):
    value = unicodedata.normalize('NFKC', value).lower().replace('−', '-')
    return re.findall(r'[+-](?=\s*\d)|\w+|[%‰‱<>=≤≥±/⁄×÷]', value)


def validate_draft(draft, source):
    if not isinstance(draft.get('summary'), str) or not 50 <= len(draft['summary'].split()) <= 200:
        raise ValueError('Briefing summary must contain 50–200 words')
    script = draft.get('script', '')
    modern = draft.get('scriptFormat') == SCRIPT_FORMAT
    minimum, maximum = (400, 530) if modern else (200, 420)
    if not isinstance(script, str) or not minimum <= len(script.split()) <= maximum:
        count = len(script.split()) if isinstance(script, str) else 0
        raise ValueError(f'Narration must contain {minimum}–{maximum} words (received {count})')
    if modern:
        if not script.startswith(OPENING) or not script.endswith(CLOSING) or not any(note in script for note in (DISCLOSURE, LEGACY_DISCLOSURE)):
            raise ValueError('Narration must retain the AJPC opening, closing, and educational note')
        authors = source.get('authors', [])
        intro = normalized_words(script[:1600])
        name = normalized_words(authors[0]) if authors else []
        if not name or not any(intro[i:i + len(name)] == name for i in range(len(intro))):
            raise ValueError('Narration must introduce the supplied first author')
        if len(authors) > 1 and 'and colleagues' not in script[:1600].lower():
            raise ValueError('Narration must acknowledge the first author and colleagues')
    elif not script.startswith((DISCLOSURE, LEGACY_DISCLOSURE)):
        raise ValueError('Narration must begin with the educational note')
    if any(character.isnumeric() or unicodedata.category(character) == 'Sm' or character in '%‰‱/' for character in script):
        raise ValueError('Narration must use spoken words for numbers, units, and mathematical comparisons')
    if not draft.get('limitations'):
        raise ValueError('Briefing must state study limitations')
    claims = draft.get('claims', [])
    if not 3 <= len(claims) <= 8:
        raise ValueError('Briefing requires 3–8 source-backed claims')
    sections = {section['id']: section['text'] for section in source['sections']}
    for claim in claims:
        # Evidence is plain source text: angle-bracket comparisons are not HTML.
        quote = re.sub(r'\s+', ' ', str(claim.get('evidenceQuote', ''))).strip()
        section = sections.get(claim.get('sourceSection'), '')
        if not claim.get('claim') or len(quote) < 25 or quote not in section:
            raise ValueError('A claim has no exact supporting quote in its cited source section. '
                             f'Section: {claim.get("sourceSection")}. Rejected quote: {quote[:500]}. '
                             'Choose a short, continuous verbatim prose passage from that section; do not concatenate table cells.')
    return draft


def validate_narration(script, transcript):
    if normalized_words(script) != normalized_words(transcript):
        raise ValueError('Generated narration transcript differs from the checked script')
