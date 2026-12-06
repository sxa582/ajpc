"""Stable source fingerprints and deterministic checks for article briefings."""
import hashlib
import html
import json
import re
import unicodedata

DISCLOSURE = 'This is an AI-generated AJPC article briefing. It is for education, not personal medical advice.'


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
    if article.get('originalPdfSha256'):
        source['originalPdfSha256'] = article['originalPdfSha256']
    return source


def fingerprint(article):
    return hashlib.sha256(json.dumps(article_source(article), ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def normalized_words(value):
    value = unicodedata.normalize('NFKC', value).lower().replace('−', '-')
    return re.findall(r'[+-](?=\s*\d)|\w+|[%‰‱<>=≤≥±/⁄×÷]', value)


def validate_draft(draft, source):
    if not isinstance(draft.get('summary'), str) or not 50 <= len(draft['summary'].split()) <= 200:
        raise ValueError('Briefing summary must contain 50–200 words')
    script = draft.get('script', '')
    if not isinstance(script, str) or not 200 <= len(script.split()) <= 420:
        raise ValueError('Narration must contain 200–420 words')
    if not script.startswith(DISCLOSURE):
        raise ValueError('Narration must begin with the AI disclosure')
    if any(character.isnumeric() or unicodedata.category(character) == 'Sm' or character in '%‰‱/' for character in script):
        raise ValueError('Narration must use spoken words for numbers, units, and mathematical comparisons')
    if not draft.get('limitations'):
        raise ValueError('Briefing must state study limitations')
    claims = draft.get('claims', [])
    if not 3 <= len(claims) <= 8:
        raise ValueError('Briefing requires 3–8 source-backed claims')
    sections = {section['id']: section['text'] for section in source['sections']}
    for claim in claims:
        quote = plain(claim.get('evidenceQuote', ''))
        section = sections.get(claim.get('sourceSection'), '')
        if not claim.get('claim') or len(quote) < 25 or quote not in section:
            raise ValueError('A claim has no exact supporting quote in its cited source section')
    return draft


def validate_narration(script, transcript):
    if normalized_words(script) != normalized_words(transcript):
        raise ValueError('Generated narration transcript differs from the checked script')
