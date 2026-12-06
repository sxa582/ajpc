#!/usr/bin/env python3
"""Import one CC BY article from PMC EFetch into the AJPC static reader.

Uses only Python's standard library. The generated JSON is consumed by article.html.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from typing import Any, Iterable

from ncbi_http import request_bytes
from briefing_content import fingerprint
from content_policy import license_code, site_is_noncommercial, requires_original_pdf

XLINK = "{http://www.w3.org/1999/xlink}href"
EFETCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
PUBMED_EFETCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
ALLOWED_INLINE = {
    "bold": "strong",
    "italic": "em",
    "sub": "sub",
    "sup": "sup",
    "underline": "span",
    "monospace": "span",
}


class LicenseRejected(PermissionError):
    """The article does not satisfy the site's reuse policy."""


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def clean_space(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def plain_text(node: ET.Element | None) -> str:
    return clean_space("".join(node.itertext())) if node is not None else ""


def inline_html(node: ET.Element | None, excluded_tags: set[str] | None = None) -> str:
    if node is None:
        return ""
    excluded_tags = excluded_tags or set()

    def render(current: ET.Element) -> str:
        output = html.escape(current.text or "")
        for child in list(current):
            tag = local_name(child.tag)
            if tag in excluded_tags:
                output += html.escape(child.tail or "")
                continue
            body = render(child)
            if tag in ALLOWED_INLINE:
                mapped = ALLOWED_INLINE[tag]
                class_attr = ' class="underline"' if tag == "underline" else (' class="monospace"' if tag == "monospace" else "")
                output += f"<{mapped}{class_attr}>{body}</{mapped}>"
            elif tag == "ext-link":
                href = child.get(XLINK) or child.get("href") or ""
                if href.startswith(("http://", "https://")):
                    output += f'<a href="{html.escape(href, quote=True)}">{body}</a>'
                else:
                    output += body
            elif tag == "email":
                address = plain_text(child)
                output += f'<a href="mailto:{html.escape(address, quote=True)}">{body}</a>' if address else body
            elif tag in {"xref", "named-content", "sc", "styled-content", "inline-formula", "tex-math"}:
                output += body
            else:
                output += body
            output += html.escape(child.tail or "")
        return output

    return clean_space(render(node))


def first(root: ET.Element, name: str) -> ET.Element | None:
    return root.find(f".//{{*}}{name}")


def all_nodes(root: ET.Element, name: str) -> list[ET.Element]:
    return root.findall(f".//{{*}}{name}")


def normalize_pmcid(value: str) -> str:
    value = value.strip().upper()
    if value.startswith("PMC"):
        value = value[3:]
    if not value.isdigit():
        raise ValueError(f"Invalid PMCID: {value!r}")
    return f"PMC{value}"


def fetch_xml(pmcid: str, email: str, api_key: str | None = None, timeout: int = 45) -> bytes:
    params = {
        "db": "pmc",
        "id": pmcid,
        "retmode": "xml",
        "tool": "ajpc-native-reader",
        "email": email,
    }
    if api_key:
        params["api_key"] = api_key
    url = f"{EFETCH_URL}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"AJPCNativeReader/1.0 ({email})",
            "Accept": "application/xml,text/xml;q=0.9,*/*;q=0.1",
        },
    )
    try:
        return request_bytes(request, api_key, timeout)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"PMC EFetch returned HTTP {exc.code} for {pmcid}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not reach PMC EFetch for {pmcid}: {exc.reason}") from exc


def article_element(root: ET.Element) -> ET.Element:
    if local_name(root.tag) == "article":
        return root
    article = root.find(".//{*}article")
    if article is None:
        raise ValueError("The EFetch response does not contain a JATS <article> element")
    return article


def extract_ids(article: ET.Element) -> dict[str, str]:
    ids: dict[str, str] = {}
    aliases = {"pmc": "pmcid", "pmcaid": "pmcid", "pmcid-ver": "pmcid_ver", "publisher-id": "publisher_id"}
    for node in all_nodes(article, "article-id"):
        kind = (node.get("pub-id-type") or "").lower()
        key = aliases.get(kind, kind)
        value = plain_text(node)
        if key and value:
            ids[key] = value
    if ids.get("pmcid") and not ids["pmcid"].upper().startswith("PMC"):
        ids["pmcid"] = f"PMC{ids['pmcid']}"
    return ids


def extract_license(article: ET.Element) -> dict[str, str]:
    permissions = article.find('./{*}front/{*}article-meta/{*}permissions')
    if permissions is None:
        permissions = article.find('./{*}permissions')
    # A figure's own license must never grant reuse of the surrounding article.
    license_nodes = permissions.findall('./{*}license') if permissions is not None else []
    text = clean_space(" ".join(plain_text(node) for node in license_nodes))
    urls: list[str] = []
    for node in license_nodes:
        for link in node.iter():
            href = link.get(XLINK) or link.get("href")
            if href:
                urls.append(href)
    # Some PMC/JATS records print the Creative Commons URL as ordinary text
    # instead of exposing it through an xlink:href attribute.
    urls.extend(
        re.findall(
            r"https?://(?:www\.)?creativecommons\.org/licenses/[a-z-]+/\d+(?:\.\d+)?/?",
            text,
            flags=re.I,
        )
    )
    urls = list(dict.fromkeys(urls))
    normalized_urls = [url.lower().rstrip("/") + "/" for url in urls]
    allowed = {'by', 'by-nc', 'by-nc-nd'} if site_is_noncommercial() else {'by'}
    accepted = [(url, license_code(url)) for url in normalized_urls]
    accepted = [(url, parsed) for url, parsed in accepted if parsed and parsed[0] in allowed]
    if not accepted:
        raise LicenseRejected(
            "No verified article-level license permitted by this site's reuse policy. "
            f"Detected license text: {text[:220] or 'not found'}"
        )
    # Prefer an unrestricted grant if the source supplies multiple licenses.
    _, (code, version) = min(accepted, key=lambda item: ('by', 'by-nc', 'by-nc-nd').index(item[1][0]))
    return {"name": f"CC {code.upper()} {version}", "url": f'https://creativecommons.org/licenses/{code}/{version}/', "text": text}


def extract_authors(article: ET.Element) -> list[dict[str, str]]:
    authors: list[dict[str, str]] = []
    contrib_group = article.find(".//{*}article-meta/{*}contrib-group")
    if contrib_group is None:
        contrib_group = first(article, "contrib-group")
    if contrib_group is None:
        return authors
    for contrib in contrib_group.findall("./{*}contrib"):
        if (contrib.get("contrib-type") or "author") != "author":
            continue
        name = contrib.find("./{*}name")
        collab = contrib.find("./{*}collab")
        if name is not None:
            surname = plain_text(name.find("./{*}surname"))
            given = plain_text(name.find("./{*}given-names"))
            suffix = plain_text(name.find("./{*}suffix"))
            display = clean_space(" ".join(part for part in [given, surname, suffix] if part))
        else:
            display = plain_text(collab)
            surname = display
            given = ""
        if display:
            authors.append({"given": given, "surname": surname, "display": display})
    return authors


def extract_affiliations(article: ET.Element) -> list[str]:
    return [plain_text(node) for node in all_nodes(article, "aff") if plain_text(node)]


def extract_date(article: ET.Element) -> str:
    candidates = article.findall(".//{*}article-meta/{*}pub-date")
    preferred = sorted(candidates, key=lambda n: 0 if (n.get("pub-type") or n.get("date-type")) in {"epub", "electronic", "pub"} else 1)
    for node in preferred:
        year = plain_text(node.find("./{*}year"))
        month = plain_text(node.find("./{*}month")) or "1"
        day = plain_text(node.find("./{*}day")) or "1"
        if year.isdigit():
            try:
                return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
            except ValueError:
                return year
    return ""


def extract_issue_date(article: ET.Element) -> str:
    """Collection/print dates describe an issue; epub dates describe a paper."""
    candidates = article.findall('.//{*}article-meta/{*}pub-date')
    for kind in ('collection', 'ppub', 'print'):
        for node in candidates:
            if kind not in {node.get('pub-type'), node.get('date-type'), node.get('publication-format')}:
                continue
            year = plain_text(node.find('./{*}year'))
            month = plain_text(node.find('./{*}month')) or '1'
            day = plain_text(node.find('./{*}day')) or '1'
            try:
                return date(int(year), int(month), int(day)).isoformat()
            except ValueError:
                continue
    return ''


def parse_list(node: ET.Element) -> dict[str, Any]:
    ordered = (node.get("list-type") or "").lower() in {"order", "ordered", "number", "roman-lower", "roman-upper", "alpha-lower", "alpha-upper"}
    items = []
    for item in node.findall("./{*}list-item"):
        item_html = " ".join(inline_html(p) for p in item.findall("./{*}p")) or inline_html(item)
        if item_html:
            items.append(item_html)
    return {"type": "list", "ordered": ordered, "items": items}


def graphic_source(fig: ET.Element, pmcid: str) -> str:
    graphic = fig.find(".//{*}graphic")
    if graphic is None:
        graphic = fig.find(".//{*}inline-graphic")
    if graphic is None:
        return ""
    href = graphic.get(XLINK) or graphic.get("href") or ""
    if not href:
        return ""
    if href.startswith(("http://", "https://", "/")):
        return href
    return f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/bin/{urllib.parse.quote(href)}"


def table_html(table_wrap: ET.Element) -> str:
    table = table_wrap.find(".//{*}table")
    if table is None:
        return ""
    rows: list[str] = []
    for row in table.findall(".//{*}tr"):
        cells: list[str] = []
        for cell in list(row):
            tag = local_name(cell.tag)
            if tag not in {"td", "th"}:
                continue
            safe_tag = tag
            colspan = cell.get("colspan")
            rowspan = cell.get("rowspan")
            attrs = ""
            if colspan and colspan.isdigit():
                attrs += f' colspan="{colspan}"'
            if rowspan and rowspan.isdigit():
                attrs += f' rowspan="{rowspan}"'
            cells.append(f"<{safe_tag}{attrs}>{inline_html(cell)}</{safe_tag}>")
        if cells:
            rows.append(f"<tr>{''.join(cells)}</tr>")
    return f"<table>{''.join(rows)}</table>" if rows else ""


def display_block(node: ET.Element, pmcid: str) -> dict[str, Any] | None:
    tag = local_name(node.tag)
    label = plain_text(node.find("./{*}label"))
    caption_node = node.find("./{*}caption")
    caption = " ".join(inline_html(p) for p in caption_node.findall("./{*}p")) if caption_node is not None else ""
    if tag == "fig":
        return {
            "type": "figure",
            "label": label,
            "caption": caption,
            "src": graphic_source(node, pmcid),
            "alt": clean_space(f"{label} {plain_text(caption_node)}"),
        }
    if tag == "table-wrap":
        return {
            "type": "table",
            "label": label,
            "caption": caption,
            "html": table_html(node),
        }
    return None


def parse_direct_blocks(container: ET.Element, pmcid: str) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    for child in list(container):
        tag = local_name(child.tag)
        if tag in {"title", "label", "sec"}:
            continue
        if tag == "p":
            value = inline_html(child, {"fig", "table-wrap"})
            if value:
                blocks.append({"type": "paragraph", "html": value})
            for embedded in child.iter():
                parsed_display = display_block(embedded, pmcid)
                if parsed_display:
                    blocks.append(parsed_display)
        elif tag == "list":
            parsed = parse_list(child)
            if parsed["items"]:
                blocks.append(parsed)
        elif tag in {"fig", "table-wrap"}:
            parsed_display = display_block(child, pmcid)
            if parsed_display:
                blocks.append(parsed_display)
        elif tag in {"disp-quote", "boxed-text", "verse-group"}:
            value = inline_html(child)
            if value:
                blocks.append({"type": "quote", "html": value})
        elif tag in {"def-list", "alternatives", "supplementary-material", "media"}:
            value = plain_text(child)
            if value:
                blocks.append({"type": "paragraph", "text": value})
    return blocks


def parse_sections(article: ET.Element, pmcid: str) -> list[dict[str, Any]]:
    body = article.find(".//{*}body")
    if body is None:
        return []
    sections: list[dict[str, Any]] = []

    def walk(sec: ET.Element, level: int = 1) -> None:
        title = plain_text(sec.find("./{*}title")) or "Untitled section"
        blocks = parse_direct_blocks(sec, pmcid)
        sections.append({"title": title, "level": level, "blocks": blocks})
        for nested in sec.findall("./{*}sec"):
            walk(nested, level + 1)

    top_sections = body.findall("./{*}sec")
    if top_sections:
        # Editorials and other short article types often place their main
        # narrative directly under <body>, followed by titled disclosure
        # sections. Keep those direct blocks instead of dropping them merely
        # because at least one <sec> is also present.
        direct_blocks = parse_direct_blocks(body, pmcid)
        if direct_blocks:
            sections.append({"title": "Article", "level": 1, "blocks": direct_blocks})
        for section in top_sections:
            walk(section)
    else:
        blocks = parse_direct_blocks(body, pmcid)
        if blocks:
            sections.append({"title": "Article", "level": 1, "blocks": blocks})
    return sections


def extract_abstract(article: ET.Element) -> list[dict[str, str]]:
    abstracts = article.findall('./{*}front/{*}article-meta/{*}abstract')
    if not abstracts:
        abstracts = article.findall('.//{*}article-meta/{*}abstract')
    if not abstracts:
        abstracts = all_nodes(article, 'abstract')
    # Elsevier often puts author highlights before the actual study abstract.
    alternate = {'author-highlights', 'highlights', 'graphical', 'graphical-abstract', 'toc', 'teaser'}
    abstract = next((node for node in abstracts if node.get('abstract-type', '').lower() not in alternate
                     and plain_text(node.find('./{*}title')).lower() not in {'highlights', 'graphical abstract'}),
                    abstracts[0] if abstracts else None)
    if abstract is None:
        return []
    items: list[dict[str, str]] = []
    for child in list(abstract):
        tag = local_name(child.tag)
        if tag == "title":
            continue
        if tag == "p":
            items.append({"html": inline_html(child)})
        elif tag == "sec":
            title = plain_text(child.find("./{*}title"))
            for paragraph in child.findall("./{*}p"):
                prefix = f"<strong>{html.escape(title)}:</strong> " if title else ""
                items.append({"html": prefix + inline_html(paragraph)})
    if not items and plain_text(abstract):
        items.append({"text": plain_text(abstract)})
    return items


def extract_references(article: ET.Element) -> list[dict[str, Any]]:
    def citation_text(citation: ET.Element) -> str:
        """Format structured JATS citations with readable field separators."""
        names: list[str] = []
        person_group = citation.find("./{*}person-group")
        if person_group is not None:
            for name in person_group.findall("./{*}name"):
                surname = plain_text(name.find("./{*}surname"))
                given = plain_text(name.find("./{*}given-names"))
                display = clean_space(" ".join(part for part in [surname, given] if part))
                if display:
                    names.append(display)
            names.extend(plain_text(node) for node in person_group.findall("./{*}collab") if plain_text(node))

        authors = ", ".join(names)
        if authors:
            authors = authors.rstrip(".") + "."
        title = plain_text(citation.find("./{*}article-title")) or plain_text(citation.find("./{*}chapter-title"))
        source = plain_text(citation.find("./{*}source"))
        year = plain_text(citation.find("./{*}year"))
        volume = plain_text(citation.find("./{*}volume"))
        issue = plain_text(citation.find("./{*}issue"))
        first_page = plain_text(citation.find("./{*}fpage"))
        last_page = plain_text(citation.find("./{*}lpage"))
        elocation = plain_text(citation.find("./{*}elocation-id"))
        pages = "–".join(part for part in [first_page, last_page] if part) or elocation

        publication = source
        if year:
            publication += (". " if publication else "") + year
        if volume:
            publication += (";" if publication else "") + volume
            if issue:
                publication += f"({issue})"
        if pages:
            publication += (":" if publication else "") + pages
        if publication:
            publication += "."

        identifiers: list[str] = []
        for pub_id in citation.findall("./{*}pub-id"):
            value = plain_text(pub_id)
            kind = (pub_id.get("pub-id-type") or "").lower()
            if not value:
                continue
            if kind == "doi":
                identifiers.append(f"DOI: {value}")
            elif kind == "pmid":
                identifiers.append(f"PMID: {value}")
            elif kind in {"pmc", "pmcid"}:
                identifiers.append(f"PMCID: {value if value.upper().startswith('PMC') else 'PMC' + value}")

        title_text = title.rstrip(".") + "." if title else ""
        structured = clean_space(" ".join(part for part in [authors, title_text, publication, ". ".join(identifiers)] if part))
        return structured or plain_text(citation), names, person_group is not None and person_group.find("./{*}etal") is not None

    references: list[dict[str, Any]] = []
    for ref in all_nodes(article, "ref"):
        citation = ref.find("./{*}mixed-citation")
        if citation is None:
            citation = ref.find("./{*}element-citation")
        if citation is None:
            citation = ref.find("./{*}nlm-citation")
        if citation is None:
            citation = ref
        value, names, has_etal = citation_text(citation)
        if value:
            pmid_node = citation.find("./{*}pub-id[@pub-id-type='pmid']")
            references.append({
                "text": value,
                "pmid": plain_text(pmid_node),
                "authors": names,
                "hasEtAl": has_etal,
            })
    return references


def enrich_reference_authors(article: dict[str, Any], email: str, api_key: str | None = None) -> None:
    """Replace first-author-plus-et-al JATS references with full PubMed author lists."""
    references = article.get("references") or []
    for ref in references:
        if not ref.get("pmid"):
            match = re.search(r"\bPMID:\s*(\d+)", ref.get("text", ""), re.I)
            if match:
                ref["pmid"] = match.group(1)
    pmids = list(dict.fromkeys(ref.get("pmid", "") for ref in references if ref.get("pmid")))
    if not pmids:
        return
    params = {
        "db": "pubmed",
        "id": ",".join(pmids),
        "retmode": "xml",
        "tool": "ajpc-native-reader",
        "email": email,
    }
    if api_key:
        params["api_key"] = api_key
    request = urllib.request.Request(
        f"{PUBMED_EFETCH_URL}?{urllib.parse.urlencode(params)}",
        headers={"User-Agent": f"AJPCNativeReader/1.0 ({email})", "Accept": "application/xml,text/xml"},
    )
    try:
        root = ET.fromstring(request_bytes(request, api_key))
    except Exception as exc:
        print(f"Warning: could not enrich reference authors for {article.get('pmcid', '')}: {exc}", file=sys.stderr)
        article.setdefault('importWarnings', []).append('Reference author enrichment unavailable')
        return

    pubmed_records: dict[str, dict[str, Any]] = {}
    for record in root.findall(".//PubmedArticle"):
        pmid = plain_text(record.find("./MedlineCitation/PMID"))
        values: list[str] = []
        for author_node in record.findall("./MedlineCitation/Article/AuthorList/Author"):
            collective = plain_text(author_node.find("./CollectiveName"))
            surname = plain_text(author_node.find("./LastName"))
            initials = plain_text(author_node.find("./Initials"))
            display = collective or clean_space(" ".join(part for part in [surname, initials] if part))
            if display:
                values.append(display)
        title = plain_text(record.find("./MedlineCitation/Article/ArticleTitle"))
        if pmid and values:
            pubmed_records[pmid] = {"authors": values, "title": title}

    for ref in references:
        record = pubmed_records.get(ref.get("pmid", "")) or {}
        names = record.get("authors")
        old_names = ref.get("authors") or []
        if not names:
            continue
        new_prefix = ", ".join(names).rstrip(".") + "."
        text = ref.get("text", "")
        old_prefix = ", ".join(old_names).rstrip(".") + "." if old_names else ""
        pubmed_title = record.get("title", "")
        if old_prefix and text.startswith(old_prefix):
            ref["text"] = new_prefix + text[len(old_prefix):]
        elif pubmed_title and pubmed_title in text:
            ref["text"] = new_prefix + " " + text[text.index(pubmed_title):]
        elif re.match(r"^.+?\.\s+", text):
            ref["text"] = re.sub(r"^.+?\.\s+", new_prefix + " ", text, count=1)
        else:
            continue
        ref["authors"] = names
        ref["hasEtAl"] = False

    for ref in references:
        ref.pop("pmid", None)
        ref.pop("authors", None)
        ref.pop("hasEtAl", None)


def extract_keywords(article: ET.Element) -> list[str]:
    values = [plain_text(node) for node in all_nodes(article, "kwd")]
    return list(dict.fromkeys(value for value in values if value))


def extract_copyright(article: ET.Element) -> str:
    holder = plain_text(first(article, "copyright-holder"))
    year = plain_text(first(article, "copyright-year"))
    return clean_space(" ".join(part for part in [year, holder] if part)) or "The Authors"


def parse_article(xml_bytes: bytes, requested_pmcid: str) -> dict[str, Any]:
    root = ET.fromstring(xml_bytes)
    article = article_element(root)
    ids = extract_ids(article)
    pmcid = normalize_pmcid(ids.get("pmcid") or requested_pmcid)
    license_info = extract_license(article)
    title_node = article.find(".//{*}article-meta/{*}title-group/{*}article-title")
    if title_node is None:
        title_node = first(article, "article-title")
    journal_node = article.find(".//{*}journal-meta/{*}journal-title-group/{*}journal-title")
    if journal_node is None:
        journal_node = first(article, "journal-title")
    article_type = (article.get("article-type") or "article").replace("-", " ").title()
    published = extract_date(article)
    volume = plain_text(article.find(".//{*}article-meta/{*}volume"))
    issue = plain_text(article.find(".//{*}article-meta/{*}issue"))
    fpage = plain_text(article.find(".//{*}article-meta/{*}fpage"))
    elocation = plain_text(article.find(".//{*}article-meta/{*}elocation-id"))
    article_number = elocation or ids.get("publisher_id") or fpage
    doi = ids.get("doi", "")
    record = {
        "pmcid": pmcid,
        "pmid": ids.get("pmid", ""),
        "doi": doi,
        "pmcUrl": f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/",
        "journal": plain_text(journal_node) or "American Journal of Preventive Cardiology",
        "title": plain_text(title_node),
        "articleType": article_type,
        "published": published,
        "issueDate": extract_issue_date(article),
        "pmcidVersion": ids.get('pmcid_ver', ''),
        "year": published[:4] if published else "",
        "volume": volume,
        "issue": issue,
        "articleNumber": article_number,
        "license": license_info["name"],
        "licenseUrl": license_info["url"],
        "licenseText": license_info["text"],
        "copyright": extract_copyright(article),
        "permissionNotices": plain_text(article.find('./{*}front/{*}article-meta/{*}permissions')),
        "authors": extract_authors(article),
        "affiliations": extract_affiliations(article),
        "keywords": extract_keywords(article),
        "abstract": extract_abstract(article),
        "sections": parse_sections(article, pmcid),
        "references": extract_references(article),
        "source": "PMC EFetch JATS XML",
    }
    record['contentHash'] = fingerprint(record)
    return record


def extract_pmc_image_urls(page_html: str) -> dict[str, str]:
    urls: dict[str, str] = {}
    decoded = html.unescape(page_html)
    for match in re.finditer(
        r"https://cdn\.ncbi\.nlm\.nih\.gov/pmc/blobs/[^\"'<>\s]+",
        decoded,
        flags=re.I,
    ):
        url = match.group(0)
        filename = Path(urllib.parse.urlparse(url).path).name
        if filename:
            urls.setdefault(filename, url)
    return urls


PMC_CLOUD_URL = 'https://pmc-oa-opendata.s3.amazonaws.com/'


def valid_image(data: bytes) -> bool:
    """Reject HTML challenge/error pages even when the server returns HTTP 200."""
    return (
        (data.startswith(b'\xff\xd8\xff') and b'\xff\xd9' in data[-32:])
        or (data.startswith(b'\x89PNG\r\n\x1a\n') and b'IEND' in data[-16:])
        or (data[:6] in {b'GIF87a', b'GIF89a'} and data.endswith(b';'))
        or (len(data) >= 20 and data[:4] == b'RIFF' and data[8:12] == b'WEBP'
            and int.from_bytes(data[4:8], 'little') + 8 == len(data))
        or data.startswith((b'II*\x00', b'MM\x00*'))
    )


def cloud_assets(article: dict[str, Any], email: str) -> dict[str, dict[str, str]]:
    """Resolve media in PMC's public, versioned Article Dataset (no page scraping)."""
    pmcid = normalize_pmcid(article['pmcid'])
    version = article.get('pmcidVersion') or ''
    if version and not re.fullmatch(re.escape(pmcid) + r'\.\d+', version):
        raise ValueError('Invalid PMC article version')
    prefix = f'{version}/' if version else f'{pmcid}.'
    params = {'list-type': '2', 'prefix': prefix}
    objects: list[tuple[str, str]] = []
    while True:
        request = urllib.request.Request(PMC_CLOUD_URL + '?' + urllib.parse.urlencode(params),
                                         headers={'User-Agent': f'AJPCNativeReader/1.0 ({email})'})
        root = ET.fromstring(request_bytes(request))
        for node in root.findall('./{*}Contents'):
            key = plain_text(node.find('./{*}Key'))
            etag = plain_text(node.find('./{*}ETag'))
            if re.match(re.escape(pmcid) + r'\.\d+/', key):
                objects.append((key, etag))
        if plain_text(root.find('./{*}IsTruncated')) != 'true':
            break
        token = plain_text(root.find('./{*}NextContinuationToken'))
        if not token or token == params.get('continuation-token'):
            raise RuntimeError('Incomplete PMC Cloud listing')
        params['continuation-token'] = token
    if not objects:
        raise RuntimeError(f'No PMC Cloud files found for {version or pmcid}')
    if not version:
        version = max({key.split('/')[0] for key, _ in objects}, key=lambda value: int(value.rsplit('.', 1)[1]))
    return {Path(key).name: {'url': PMC_CLOUD_URL + urllib.parse.quote(key, safe='/'), 'etag': etag}
            for key, etag in objects if key.startswith(version + '/')}


def download_assets(article: dict[str, Any], project_root: Path, email: str,
                    repair_only: bool = False) -> int:
    target_dir = project_root / 'assets' / 'pmc' / normalize_pmcid(article['pmcid'])
    figures = [block for section in article.get('sections', [])
               for block in section.get('blocks', []) if block.get('type') == 'figure' and block.get('src')]
    if not figures:
        return 0
    pending = []
    for block in figures:
        filename = Path(urllib.parse.urlparse(block['src']).path).name
        if not filename or not re.fullmatch(r'[A-Za-z0-9._-]+', filename) or filename in {'.', '..'}:
            raise ValueError('Invalid figure filename')
        destination = target_dir / filename
        good_local = destination.is_file() and valid_image(destination.read_bytes())
        if repair_only and good_local:
            continue
        pending.append((block, filename, destination, good_local))
    if not pending:
        return 0
    assets = cloud_assets(article, email)
    downloaded = 0
    for block, filename, destination, good_local in pending:
        asset = assets.get(filename)
        if not asset:
            raise RuntimeError(f'PMC Cloud is missing figure {article["pmcid"]}/{filename}')
        if not (good_local and block.get('assetETag') == asset['etag'] and block.get('sourceUrl') == asset['url']):
            request = urllib.request.Request(asset['url'], headers={'User-Agent': f'AJPCNativeReader/1.0 ({email})'})
            data = request_bytes(request)
            if not valid_image(data):
                raise ValueError(f'Invalid image response for {article["pmcid"]}/{filename}; existing file preserved')
            destination.parent.mkdir(parents=True, exist_ok=True)
            temporary = destination.with_suffix(destination.suffix + '.tmp')
            temporary.write_bytes(data)
            temporary.replace(destination)
            downloaded += 1
        block.update(src=f'assets/pmc/{article["pmcid"]}/{filename}', sourceUrl=asset['url'], assetETag=asset['etag'])
    return downloaded


def valid_pdf(data: bytes) -> bool:
    return len(data) >= 500 and data.startswith(b'%PDF-') and b'%%EOF' in data[-1024:]


def download_original_pdf(article: dict[str, Any], project_root: Path, email: str) -> int:
    """Keep noncommercial articles as unchanged official PDFs, including all notices."""
    assets = cloud_assets(article, email)
    candidates = [(name, asset) for name, asset in assets.items()
                  if re.fullmatch(re.escape(article['pmcid']) + r'\.\d+\.pdf', name)]
    if len(candidates) != 1:
        raise ValueError(f'No unambiguous original PMC PDF for {article["pmcid"]}')
    filename, asset = candidates[0]
    relative = f'assets/pmc/{article["pmcid"]}/{filename}'
    destination = project_root / relative
    data = destination.read_bytes() if destination.is_file() else b''
    unchanged = (valid_pdf(data) and article.get('originalPdfUrl') == asset['url']
                 and article.get('originalPdfETag') == asset['etag']
                 and article.get('originalPdfSha256') == hashlib.sha256(data).hexdigest())
    if not unchanged:
        request = urllib.request.Request(asset['url'], headers={'User-Agent': f'AJPCNativeReader/1.0 ({email})'})
        data = request_bytes(request)
        if not valid_pdf(data):
            raise ValueError(f'Invalid original PDF for {article["pmcid"]}; existing file preserved')
        etag = asset['etag'].strip('"')
        if re.fullmatch(r'[a-fA-F0-9]{32}', etag) and hashlib.md5(data).hexdigest().lower() != etag.lower():
            raise ValueError(f'Original PDF checksum mismatch for {article["pmcid"]}')
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix('.pdf.tmp')
        temporary.write_bytes(data)
        temporary.replace(destination)
    article.update(fullTextFormat='original-pdf', originalPdf=relative, originalPdfUrl=asset['url'],
                   originalPdfETag=asset['etag'], originalPdfSha256=hashlib.sha256(data).hexdigest())
    # The public JSON contains metadata and the source abstract only; the full work
    # is supplied as the exact source PDF, rather than an abbreviated JATS rendering.
    article['sections'] = []
    article['references'] = []
    article['contentHash'] = fingerprint(article)
    return 0 if unchanged else 1


def write_article(article: dict[str, Any], project_root: Path) -> Path:
    if requires_original_pdf(article) and (article.get('fullTextFormat') != 'original-pdf' or not article.get('originalPdfSha256')):
        raise ValueError('Noncommercial full text requires a verified, unmodified source PDF')
    destination = project_root / "data" / "articles" / f"{article['pmcid']}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(article, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(destination)
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pmcid", help="PMC identifier, e.g. PMC13330701")
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--email", default=os.environ.get("NCBI_EMAIL", ""), help="Contact email required by NCBI (or set NCBI_EMAIL)")
    parser.add_argument("--api-key", default=os.environ.get("NCBI_API_KEY"), help="Optional NCBI API key")
    parser.add_argument("--download-assets", action="store_true", help="Download figure images into the project")
    parser.add_argument("--xml-file", type=Path, help="Parse a local JATS XML file instead of contacting PMC")
    args = parser.parse_args()
    if not args.email and not args.xml_file:
        parser.error("Provide --email or set NCBI_EMAIL before contacting NCBI")
    if not args.email:
        args.email = "local-jats-import@example.invalid"
    pmcid = normalize_pmcid(args.pmcid)
    xml_bytes = args.xml_file.read_bytes() if args.xml_file else fetch_xml(pmcid, args.email, args.api_key)
    article = parse_article(xml_bytes, pmcid)
    if requires_original_pdf(article):
        download_original_pdf(article, args.project_root, args.email)
    else:
        enrich_reference_authors(article, args.email, args.api_key)
    if args.download_assets and not requires_original_pdf(article):
        count = download_assets(article, args.project_root, args.email)
        print(f"Downloaded {count} figure assets")
    destination = write_article(article, args.project_root)
    print(f"Imported {article['title']} -> {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
