"""Preserve original JATS bytes and render them with NLM's JATS stylesheet."""
import base64
import hashlib
import io
import json
import re
import unicodedata
import urllib.request
import zipfile
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from lxml import etree, html
from ncbi_http import request_bytes

ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def transform():
    parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)
    sheet = etree.parse(str(ROOT / 'scripts/vendor/jats-html.xsl'), parser)
    return etree.XSLT(sheet, access_control=etree.XSLTAccessControl.DENY_ALL)


def source_article(raw):
    parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)
    source = etree.fromstring(raw, parser)
    if any(isinstance(node, etree._Entity) for node in source.iter()):
        raise ValueError('Unresolved source entities require review before rendering')
    article = source if etree.QName(source).localname == 'article' else source.find('.//{*}article')
    if article is None:
        raise ValueError('No source article found')
    if article.getparent() is not None:
        # libxslt keys require the selected article to own its context document,
        # rather than remain attached beneath EFetch's pmc-articleset wrapper.
        article = etree.fromstring(etree.tostring(article), parser)
    return article


def render_source(raw, assets):
    original = source_article(raw)
    embedded_glyphs = {}
    # JATS can encode a private character as escaped SVG rather than an image
    # file. Display those exact source bytes as an inert image, not a placeholder.
    for index, private in enumerate(original.xpath('.//private-char[glyph-data]')):
        glyph = private.find('glyph-data')
        if glyph.get('format', '').upper() != 'SVG':
            raise ValueError('An unsupported private-character image requires review')
        data = ''.join(glyph.itertext()).encode('utf-8')
        svg = etree.fromstring(data, etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True))
        if etree.QName(svg).localname != 'svg':
            raise ValueError('Invalid private-character SVG')
        for node in svg.iter():
            if not isinstance(node.tag, str) or etree.QName(node).localname not in {'svg', 'g', 'path', 'metadata', 'title', 'desc'}:
                raise ValueError('Unsupported private-character SVG content')
            for name, value in node.attrib.items():
                if name not in {'version', 'width', 'height', 'viewBox', 'preserveAspectRatio', 'transform', 'fill', 'stroke', 'd'} or 'url(' in value.lower():
                    raise ValueError('Unsafe private-character SVG attribute')
        filename = f'__source-glyph-{index}.svg'
        embedded_glyphs[filename] = 'data:image/svg+xml;base64,' + base64.b64encode(data).decode('ascii')
        graphic = etree.Element('inline-graphic', attrib={'{http://www.w3.org/1999/xlink}href': filename})
        etree.SubElement(graphic, 'alt-text').text = private.get('description') or private.get('name') or 'Original source character'
        graphic.tail = private.tail
        private.getparent().replace(private, graphic)
    # Structured citation fields need separators for readable technical display.
    # Only whitespace is added to the rendering tree; archived bytes stay exact.
    for citation in original.xpath('.//element-citation'):
        for node in citation.iter():
            if node is not citation and not node.tail:
                node.tail = ' '
    result = transform()(original, css=etree.XSLT.strparam('../../assets/vendor/jats-preview.css'))
    document = html.document_fromstring(str(result))
    for node in document.xpath('//*[@id="article-front"]/*[1] | //*[@id="article-footer"]'):
        if node.getparent() is not None:
            details = etree.Element('details', attrib={'class': 'source-record'})
            summary = etree.SubElement(details, 'summary')
            summary.text = 'Publication details and original source notices'
            node.getparent().replace(node, details)
            details.append(node)
    for node in list(document.iter()):
        tag = str(node.tag).lower()
        if tag.startswith('mml:'):
            tag = tag.split(':', 1)[1]
            node.tag = tag
        if tag in {'script', 'iframe', 'object', 'embed', 'form', 'input', 'button', 'base', 'meta'}:
            if tag == 'meta' and node.get('charset'):
                continue
            parent = node.getparent()
            if parent is not None:
                parent.remove(node)
            continue
        for attribute in list(node.attrib):
            if attribute.lower().startswith('on') or attribute.lower() in {'srcdoc', 'formaction', 'style', 'srcset', 'xlink:href', 'background'}:
                del node.attrib[attribute]
        for attribute in ('href', 'src'):
            value = node.get(attribute)
            if not value:
                continue
            if tag == 'link' and attribute == 'href':
                node.set(attribute, '../../assets/vendor/jats-preview.css')
                continue
            if value.startswith('#'):
                continue
            parsed = urlparse(value)
            filename = Path(parsed.path).name
            if tag == 'img' and attribute == 'src' and filename in embedded_glyphs:
                node.set(attribute, embedded_glyphs[filename])
                continue
            asset = assets.get(filename)
            if asset is None and tag == 'img':
                for extension in ('.webp', '.png', '.jpg', '.gif'):
                    asset = assets.get(str(Path(filename).with_suffix(extension)))
                    if asset:
                        break
            if asset:
                url = urlparse(asset['url'])
                local = asset.get('local') and re.fullmatch(r'\.\./\.\./assets/pmc/PMC\d+/[A-Za-z0-9._-]+', asset['url'])
                if not local and (url.scheme != 'https' or url.hostname != 'pmc-oa-opendata.s3.amazonaws.com'):
                    raise ValueError('Unexpected source asset host')
                node.set(attribute, asset['url'])
            elif tag == 'img' and attribute == 'src':
                raise ValueError(f'Unresolved source graphic: {filename}')
            elif parsed.scheme not in {'http', 'https', 'mailto'}:
                node.attrib.pop(attribute, None)
            if tag == 'a' and node.get('href') and not node.get('href').startswith('#'):
                node.set('target', '_blank')
                node.set('rel', 'noopener noreferrer')
    head = document.find('head')
    etree.SubElement(head, 'meta', charset='utf-8')
    etree.SubElement(head, 'meta', name='viewport', content='width=device-width, initial-scale=1')
    etree.SubElement(head, 'meta', attrib={'http-equiv': 'Content-Security-Policy', 'content': "default-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https://pmc-oa-opendata.s3.amazonaws.com; script-src 'none'; base-uri 'none'; form-action 'none'"})
    style = etree.SubElement(head, 'style')
    style.text = 'body{margin:0 auto;padding:20px;max-width:1000px;background:white;color:#20252b;font-size:17px;line-height:1.65}img{max-width:100%;height:auto}table{max-width:100%;display:block;overflow-x:auto}a{color:#9d1d35}pre{white-space:pre-wrap}h1,h2,h3,h4,p,td,th{overflow-wrap:anywhere}'
    normalized = lambda value: re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', value).casefold())
    displayed = normalized(document.text_content())
    for text in original.xpath('.//body//text() | .//back//text()'):
        if any(isinstance(node.tag, str) and etree.QName(node).localname in {'tex-math', 'annotation', 'annotation-xml'} for node in [text.getparent(), *text.getparent().iterancestors()]):
            continue
        excerpt = normalized(str(text))
        if len(excerpt) >= 40 and excerpt not in displayed:
            raise ValueError(f'The source renderer omitted a body or back-matter passage: {str(text)[:120]}')
    return html.tostring(document, encoding='utf-8', doctype='<!doctype html>')


def complete_source_media(article, raw, assets, root):
    """Recover original inline graphics absent from the new Cloud dataset."""
    from import_pmc import valid_image
    assets = dict(assets)
    names = set()
    for node in source_article(raw).xpath('.//*[local-name()="graphic" or local-name()="inline-graphic"]'):
        value = node.get('{http://www.w3.org/1999/xlink}href') or node.get('href') or ''
        name = Path(urlparse(value).path).name
        if name and re.fullmatch(r'[A-Za-z0-9._-]+', name):
            if name not in assets and not any(str(Path(name).with_suffix(ext)) in assets for ext in ('.webp', '.png', '.jpg', '.gif')):
                names.add(name)
    old_path = root / f'data/articles/{article["pmcid"]}.json'
    previous = json.loads(old_path.read_text(encoding='utf-8')) if old_path.exists() else {}
    cached = previous.get('sourceMedia', {}) if previous.get('sourceXmlSha256') == hashlib.sha256(raw).hexdigest() else {}
    media = {}
    missing = []
    for name in sorted(names):
        relative = f'assets/pmc/{article["pmcid"]}/{name}'
        target = root / relative
        stored = cached.get(name, {})
        data = target.read_bytes() if target.is_file() else b''
        if valid_image(data) and stored.get('sha256') == hashlib.sha256(data).hexdigest():
            media[name] = stored
        else:
            missing.append(name)
        assets[name] = {'url': '../../' + relative, 'local': True}
    if missing:
        url = f'https://www.ebi.ac.uk/europepmc/webservices/rest/{article["pmcid"]}/supplementaryFiles'
        request = urllib.request.Request(url, headers={'User-Agent': 'AJPC-Noncommercial-Reader/1.0 (+https://github.com/sxa582/ajpc)'})
        archive_bytes = request_bytes(request, timeout=90)
        if len(archive_bytes) > 100_000_000:
            raise ValueError('The source-media archive exceeds the reviewed size limit')
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
            for name in missing:
                matches = [info for info in archive.infolist() if Path(info.filename).name == name and not info.is_dir()]
                if len(matches) != 1 or matches[0].file_size > 30_000_000:
                    raise ValueError(f'No unambiguous original media file for {article["pmcid"]}/{name}')
                data = archive.read(matches[0])
                if not valid_image(data):
                    raise ValueError('The source-media archive did not contain a valid image')
                relative = f'assets/pmc/{article["pmcid"]}/{name}'
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                media[name] = {'src': relative, 'sourceUrl': url, 'sha256': hashlib.sha256(data).hexdigest()}
    if media:
        article['sourceMedia'] = media
    return assets


def preserve_source_document(article, raw, assets, root):
    """No summaries or revised article prose: archive raw XML and format its source."""
    pmcid = article['pmcid']
    if not re.fullmatch(r'PMC\d+', pmcid):
        raise ValueError('Invalid article identifier')
    assets = complete_source_media(article, raw, assets, root)
    rendered = render_source(raw, assets)
    locations = {'sourceXml': (f'data/sources/{pmcid}.xml', raw),
                 'sourceHtml': (f'data/fulltext/{pmcid}.html', rendered)}
    for key, (relative, data) in locations.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + '.tmp')
        temporary.write_bytes(data)
        temporary.replace(target)
        article[key] = relative
        article[key + 'Sha256'] = hashlib.sha256(data).hexdigest()
    pdfs = [value['url'] for name, value in assets.items() if re.fullmatch(re.escape(pmcid) + r'\.\d+\.pdf', name)]
    if len(pdfs) == 1:
        article['originalPdfUrl'] = pdfs[0]
    article['fullTextFormat'] = 'source-html'
    article['sections'] = []
    article['references'] = []
