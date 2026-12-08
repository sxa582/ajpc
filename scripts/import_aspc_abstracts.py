"""Import the supplied ASPC congress DOCX without rewriting scientific content.

Usage: python scripts/import_aspc_abstracts.py SOURCE.docx
Generated data and exact embedded image bytes are committed; the DOCX stays local.
"""
import argparse
import hashlib
import html
import io
import json
import re
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
from zipfile import ZipFile

from lxml import etree as E
from lxml import html as H

ROOT = Path(__file__).resolve().parents[1]
NS = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
      'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
      'wp': 'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}
W = '{' + NS['w'] + '}'
HEADING = re.compile(r'^(S|CR)\s*(\d+)\s*[-–—]\s*(.+)$', re.S)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def visible(node):
    return ''.join((n.text or '') if n.tag == W + 't' else '\n' if n.tag in (W + 'br', W + 'cr')
                   else '\t' if n.tag == W + 'tab' else '' for n in node.iter())


def compact(text):
    return re.sub(r'\s+', '', text)


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


class Converter:
    def __init__(self, source):
        self.zip = ZipFile(io.BytesIO(Path(source).read_bytes()))
        self.doc = E.fromstring(self.zip.read('word/document.xml'))
        self.relationships = {r.get('Id'): r for r in E.fromstring(self.zip.read('word/_rels/document.xml.rels'))}
        self.media = {}
        self.image_count = 0
        self.table_count = 0
        self.numbers = {}
        self.counters = {}
        if 'word/numbering.xml' in self.zip.namelist():
            numbering = E.fromstring(self.zip.read('word/numbering.xml'))
            abstracts = {a.get(W+'abstractNumId'): a for a in numbering.findall('w:abstractNum', NS)}
            for num in numbering.findall('w:num', NS):
                abstract = abstracts[num.find('w:abstractNumId', NS).get(W+'val')]
                levels = {}
                for level in abstract.findall('w:lvl', NS):
                    start_node = level.find('w:start', NS)
                    label_node = level.find('w:lvlText', NS)
                    levels[level.get(W+'ilvl')] = (level.find('w:numFmt', NS).get(W+'val'),
                        int(start_node.get(W+'val')) if start_node is not None else 1,
                        label_node.get(W+'val') if label_node is not None else '')
                for override in num.findall('w:lvlOverride', NS):
                    start = override.find('w:startOverride', NS)
                    if start is not None:
                        key = override.get(W+'ilvl')
                        levels[key] = (levels[key][0], int(start.get(W+'val')), levels[key][2])
                self.numbers[num.get(W+'numId')] = levels

    def validate_source(self):
        for tag in ('ins', 'del', 'txbxContent', 'object', 'sym', 'footnoteReference', 'endnoteReference'):
            if self.doc.findall('.//w:' + tag, NS):
                raise ValueError('Unsupported source content requires review: ' + tag)
        if self.doc.xpath('//*[local-name()="oMath" or local-name()="imagedata"]'):
            raise ValueError('Review equations or legacy images before import')
        for crop in self.doc.findall('.//a:srcRect', NS):
            if any(int(v) for v in crop.attrib.values()):
                raise ValueError('Image crop needs explicit preservation')

    def image(self, drawing):
        images = []
        for blip in drawing.findall('.//a:blip', NS):
            rid = blip.get('{' + NS['r'] + '}embed')
            rel = self.relationships[rid]
            if rel.get('TargetMode') == 'External':
                raise ValueError('External image is not a frozen source asset')
            target = PurePosixPath('word') / rel.get('Target')
            if '..' in target.parts:
                raise ValueError('Unexpected image path')
            data = self.zip.read(str(target))
            from PIL import Image
            with Image.open(io.BytesIO(data)) as image:
                image.verify()
            with Image.open(io.BytesIO(data)) as image:
                width, height = image.size
                suffix = {'PNG': '.png', 'JPEG': '.jpg'}[image.format]
            sha = digest(data)
            name = sha + suffix
            self.media[name] = {'bytes': data, 'sha256': sha, 'width': width, 'height': height}
            self.image_count += 1
            images.append(f'<img class="abstract-figure" src="../../assets/aspc/2025/{name}" '
                          f'width="{width}" height="{height}" loading="lazy" alt="Figure from this abstract; see the accompanying source caption." />')
        return ''.join(images)

    def inline(self, node):
        output = []
        for child in node:
            tag = E.QName(child).localname
            if tag == 'r':
                content = self.inline(child)
                props = child.find('w:rPr', NS)
                if props is not None:
                    for prop, wrapper in [('b', 'strong'), ('i', 'em'), ('u', 'u'), ('strike', 's')]:
                        item = props.find('w:' + prop, NS)
                        if item is not None and item.get(W+'val', 'true') not in ('0', 'false', 'none'):
                            content = f'<{wrapper}>{content}</{wrapper}>'
                    align = props.find('w:vertAlign', NS)
                    if align is not None and align.get(W+'val') in ('superscript', 'subscript'):
                        wrapper = 'sup' if align.get(W+'val') == 'superscript' else 'sub'
                        content = f'<{wrapper}>{content}</{wrapper}>'
                output.append(content)
            elif tag == 't':
                output.append(html.escape(child.text or ''))
            elif tag in ('br', 'cr'):
                output.append('<br />\n')
            elif tag == 'tab':
                output.append('\t')
            elif tag == 'drawing':
                output.append(self.image(child))
            elif tag == 'hyperlink':
                content = self.inline(child)
                rel = self.relationships.get(child.get('{' + NS['r'] + '}id'))
                url = rel.get('Target', '') if rel is not None else ''
                if urlsplit(url).scheme.lower() in ('http', 'https', 'mailto'):
                    content = f'<a href="{html.escape(url, quote=True)}" rel="noopener noreferrer">{content}</a>'
                output.append(content)
            elif tag not in ('pPr', 'rPr', 'instrText', 'fldChar', 'proofErr', 'bookmarkStart', 'bookmarkEnd', 'lastRenderedPageBreak'):
                output.append(self.inline(child))
        return ''.join(output)

    def paragraph(self, p):
        content = self.inline(p)
        if not content.strip():
            return ''
        num = p.find('w:pPr/w:numPr', NS)
        if num is not None:
            number = num.find('w:numId', NS).get(W+'val')
            level_node = num.find('w:ilvl', NS)
            level = level_node.get(W+'val') if level_node is not None else '0'
            fmt, start, label = self.numbers[number][level]
            key = (number, level)
            self.counters[key] = self.counters.get(key, start - 1) + 1
            if fmt == 'bullet':
                return f'<ul class="source-list"><li>{content}</li></ul>'
            types = {'decimal': '1', 'lowerLetter': 'a', 'upperLetter': 'A', 'lowerRoman': 'i', 'upperRoman': 'I'}
            if fmt not in types:
                raise ValueError('Unsupported numbering: ' + fmt)
            # Word autoformatted one numeric range as a list with the label %1.0.
            # A browser's default 1. marker would silently change the displayed value.
            if label != '%' + str(int(level) + 1) + '.':
                if fmt != 'decimal':
                    raise ValueError('Review custom non-decimal numbering')
                def substitute(match):
                    other_level = str(int(match[1]) - 1)
                    return str(self.counters.get((number, other_level), self.numbers[number][other_level][1]))
                marker = re.sub(r'%(\d+)', substitute, label)
                accessible = html.escape(marker + ' ' + visible(p), quote=True)
                return f'<ol class="source-list custom-number"><li data-marker="{html.escape(marker, quote=True)}" aria-label="{accessible}">{content}</li></ol>'
            return f'<ol class="source-list" type="{types[fmt]}" start="{self.counters[key]}"><li>{content}</li></ol>'
        return f'<p>{content}</p>'

    def table(self, table):
        self.table_count += 1
        rows = []
        active = {}
        for tr in table.findall('w:tr', NS):
            cells = []
            col = 0
            before = tr.find('w:trPr/w:gridBefore', NS)
            if before is not None:
                col = int(before.get(W+'val'))
            next_active = {}
            for tc in tr.findall('w:tc', NS):
                span = tc.find('w:tcPr/w:gridSpan', NS)
                colspan = int(span.get(W+'val')) if span is not None else 1
                merge = tc.find('w:tcPr/w:vMerge', NS)
                if merge is not None and merge.get(W+'val', 'continue') == 'continue':
                    if visible(tc).strip() or tc.findall('.//w:drawing', NS):
                        raise ValueError('Substantive merged continuation requires review')
                    parent = active[col]
                    parent['rowspan'] += 1
                    next_active[col] = parent
                else:
                    cell = {'colspan': colspan, 'rowspan': 1, 'html': ''.join(self.block(n) for n in tc)}
                    cells.append(cell)
                    if merge is not None:
                        next_active[col] = cell
                col += colspan
            active = next_active
            rows.append(cells)
        content = ''.join('<tr>' + ''.join(f'<td colspan="{c["colspan"]}" rowspan="{c["rowspan"]}">{c["html"]}</td>' for c in row) + '</tr>' for row in rows)
        return '<div class="abstract-table" tabindex="0" role="region" aria-label="Abstract table"><table><tbody>' + content + '</tbody></table></div>'

    def block(self, node):
        if node.tag == W+'p':
            return self.paragraph(node)
        if node.tag == W+'tbl':
            return self.table(node)
        return ''


def import_document(source, root=ROOT):
    source = Path(source)
    source_bytes = source.read_bytes()
    converter = Converter(source)
    converter.validate_source()
    groups = []
    for block in converter.doc.find('w:body', NS):
        match = HEADING.match(visible(block).strip()) if block.tag == W+'p' else None
        if match:
            groups.append({'match': match, 'heading': visible(block).strip(), 'blocks': []})
        elif groups and block.tag in (W+'p', W+'tbl'):
            groups[-1]['blocks'].append(block)
    records = []
    seen = set()
    for position, group in enumerate(groups):
        match = group['match']
        code = match[1] + match[2]
        if code in seen:
            raise ValueError('Duplicate abstract: ' + code)
        seen.add(code)
        paragraphs = [visible(n).strip() for n in group['blocks'] if n.tag == W+'p']
        corresponding = next((p for p in paragraphs if p.startswith('Corresponding Author:')), '')
        if not corresponding:
            raise ValueError('Missing corresponding author: ' + code)
        area = next((p.partition(':')[2].strip() for p in paragraphs if p.startswith('Therapeutic Area:')), '')
        source_text = '\n'.join(visible(n) for n in group['blocks'])
        body_html = '\n'.join(converter.block(n) for n in group['blocks'])
        rendered_text = H.fragment_fromstring(body_html, create_parent='div').text_content()
        if compact(source_text) != compact(rendered_text):
            raise ValueError('Source text conservation failed: ' + code)
        metadata = {'id': code, 'number': f'{match[1]} {match[2]}', 'title': match[3].strip(),
                    'type': 'Case report' if match[1] == 'CR' else 'Scientific abstract',
                    'correspondingAuthor': corresponding.partition(':')[2].strip(),
                    'therapeuticArea': area, 'order': position,
                    'url': f'aspc/2025/{code}.html', 'text': source_text}
        records.append((metadata, {'sourceHeading': group['heading'], 'sourceTextSha256': digest(source_text.encode()),
                                  'html': body_html}))
    if len(records) != 175 or sum(r['type'] == 'Case report' for r, _ in records) != 23:
        raise ValueError('Unexpected source collection; review before publishing')
    if digest(source.read_bytes()) != digest(source_bytes):
        raise ValueError('Source changed during import')
    # Only publish after every abstract passes conservation and completeness checks.
    data_dir = root / 'data/aspc/2025'
    for metadata, content in records:
        dump(data_dir / (metadata['id'] + '.json'), {**metadata, **content})
    dump(data_dir / 'index.json', [m for m, _ in records])
    media_dir = root / 'assets/aspc/2025'
    media_dir.mkdir(parents=True, exist_ok=True)
    for name, media in converter.media.items():
        (media_dir / name).write_bytes(media['bytes'])
    manifest = {'title': 'Abstracts from the ASPC 2025 Congress on CVD Prevention',
                'year': 2025, 'dates': 'August 1–3, 2025', 'location': 'Boston, MA',
                'sourceFilename': source.name, 'sourceSha256': digest(source_bytes),
                'abstracts': len(records), 'scientificAbstracts': 152, 'caseReports': 23,
                'tables': converter.table_count, 'figureOccurrences': converter.image_count,
                'media': {n: {k: v for k, v in m.items() if k != 'bytes'} for n, m in converter.media.items()}}
    dump(data_dir / 'manifest.json', manifest)
    print(json.dumps({k: v for k, v in manifest.items() if k != 'media'}, ensure_ascii=True))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    args = parser.parse_args()
    import_document(args.source)
