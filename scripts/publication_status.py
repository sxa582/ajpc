"""Verify current article status before automated scientific summaries.

PubMed remains the preferred status source. An article awaiting PubMed indexing
may instead pass an exact, released PMC-source check and live Crossref checks.
An actual flag, identity conflict or unavailable status service fails closed.
"""
import hashlib
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from ncbi_http import request_bytes

ROOT = Path(__file__).resolve().parents[1]
EUTILS = 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/'
IDCONV = 'https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/'
CROSSREF = 'https://api.crossref.org/works'
JOURNAL = 'american journal of preventive cardiology'
ISSN = '2666-6677'
BLOCKED_LINKS = {'RetractionIn', 'RetractionOf', 'ExpressionOfConcernIn', 'ExpressionOfConcernFor', 'ErratumIn', 'ErratumFor', 'UpdateIn', 'UpdateOf', 'CorrectedandRepublishedIn', 'CorrectedandRepublishedFrom', 'RetractedandRepublishedIn', 'RetractedandRepublishedFrom'}
STATUS_TERMS = ('retract', 'withdraw', 'expression of concern', 'expression-of-concern', 'errat', 'corrig', 'correct', 'update', 'republish')
TITLE_TERMS = ('retract', 'withdrawn', 'withdrawal', 'expression of concern', 'erratum', 'corrigendum', 'correction to:', 'correction:')


class PublicationStatusError(ValueError):
    """A safe-to-log publication-status blocker, without request URLs or keys."""


class PublicationRecordMissing(PublicationStatusError):
    """A valid PubMed response contained no record, not a flagged record."""


def xml_record(data, service):
    try:
        if b'<!ENTITY' in data.upper():
            raise ValueError('Entity declarations are not supported')
        return ET.fromstring(data)
    except (ValueError, ET.ParseError):
        raise PublicationStatusError(f'{service} returned invalid XML') from None


def json_record(data, service):
    try:
        result = json.loads(data)
        if not isinstance(result, dict):
            raise ValueError('Expected a JSON object')
        return result
    except (ValueError, UnicodeError):
        raise PublicationStatusError(f'{service} returned invalid JSON') from None


def retrieve(url, service, params=None, api_key=None):
    if params:
        url += '?' + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={'User-Agent': 'AJPCNativeReader/1.0 (+https://ajpcardio.com/)','Accept': 'application/json, application/xml, text/xml'})
    try:
        return request_bytes(request, api_key, timeout=20, attempts=3)
    except Exception as exc:
        # Never include a request URL (the NCBI key can appear in its query).
        raise PublicationStatusError(f'{service} request failed ({type(exc).__name__})') from None


def normalized_doi(value):
    return str(value or '').strip().lower().removeprefix('https://doi.org/')


def normalized_pmcid(value):
    value = str(value or '').strip().upper()
    return 'PMC' + value if value.isdigit() else value


def text_of(node):
    return ' '.join(''.join(node.itertext()).split()) if node is not None else ''


def flagged(value, terms=STATUS_TERMS):
    value = str(value or '').lower()
    return any(word in value for word in terms)


def pubmed_record(xml_bytes, pmid):
    root = xml_record(xml_bytes, 'PubMed')
    if root.tag != 'PubmedArticleSet' or root.find('.//ERROR') is not None or root.find('.//Error') is not None:
        raise PublicationStatusError('PubMed returned an unexpected or error response')
    records = root.findall('.//PubmedArticle')
    record = next((record for record in records
                   if record.findtext('./MedlineCitation/PMID') == str(pmid)), None)
    if record is None:
        if records or root.findall('.//PubmedBookArticle'):
            raise PublicationStatusError('PubMed returned a different article identity')
        raise PublicationRecordMissing('PubMed has no record for the requested PMID')
    return record


def publication_types(record):
    return {text_of(node).lower() for node in record.findall('.//PublicationType')}


def adverse_publication_type(record):
    return any('retract' in value or 'expression of concern' in value or 'published erratum' in value or 'withdraw' in value
               for value in publication_types(record))


def verified_preprint(link, final_pmid, fetch_preprint):
    """Only a PubMed-identified preprint may be the predecessor of a journal article."""
    predecessor = text_of(link.find('./PMID'))
    if not re.fullmatch(r'[0-9]+', predecessor) or predecessor == str(final_pmid) or fetch_preprint is None:
        return False
    try:
        record = pubmed_record(fetch_preprint(predecessor), predecessor)
    except PublicationRecordMissing:
        # Missing linked evidence must not be mistaken for a missing final article.
        raise PublicationStatusError('PubMed linked preprint is unavailable; editorial review required') from None
    types = publication_types(record)
    if 'preprint' not in types or adverse_publication_type(record):
        return False
    if flagged(text_of(record.find('./MedlineCitation/Article/ArticleTitle')), TITLE_TERMS):
        return False
    # PubMed may label a preprint as both Journal Article and Preprint.
    # Require the explicit Preprint type AND a reciprocal link to this exact
    # published article. All other adverse notices still require review.
    links = record.findall('./MedlineCitation/CommentsCorrectionsList/CommentsCorrections')
    reciprocal = lambda node: node.get('RefType') == 'UpdateIn' and text_of(node.find('./PMID')) == str(final_pmid)
    return any(reciprocal(node) for node in links) and not any(
        node.get('RefType') in BLOCKED_LINKS and not reciprocal(node) for node in links)


def check_record(xml_bytes, pmid, article=None, require_identity=False, fetch_preprint=None):
    record = pubmed_record(xml_bytes, pmid)
    types = publication_types(record)
    if adverse_publication_type(record):
        raise PublicationStatusError('PubMed flags a retraction, concern, withdrawal, or correction')
    links = [node for node in record.findall('.//CommentsCorrections') if node.get('RefType') in BLOCKED_LINKS]
    if any(node.get('RefType') != 'UpdateOf' for node in links):
        raise PublicationStatusError('PubMed has a correction, update, concern, or retraction link requiring editorial review')
    if flagged(text_of(record.find('./MedlineCitation/Article/ArticleTitle')), TITLE_TERMS):
        raise PublicationStatusError('PubMed title requires editorial review')
    identity_matches = False
    if article:
        doi = normalized_doi(article.get('doi'))
        pmcid = normalized_pmcid(article.get('pmcid'))
        dois = {normalized_doi(text_of(n)) for n in record.findall('./PubmedData/ArticleIdList/ArticleId[@IdType="doi"]') + record.findall('./MedlineCitation/Article/ELocationID[@EIdType="doi"]') if text_of(n)}
        pmcids = {normalized_pmcid(text_of(n)) for n in record.findall('./PubmedData/ArticleIdList/ArticleId[@IdType="pmc"]') if text_of(n)}
        if (doi and dois and doi not in dois) or (pmcid and pmcids and pmcid not in pmcids):
            raise PublicationStatusError('PubMed DOI or PMCID conflicts with the AJPC source')
        identity_matches = bool((doi and doi in dois) or (pmcid and pmcid in pmcids))
        if require_identity and not identity_matches:
            raise PublicationStatusError('Resolved PubMed record lacks a matching DOI or PMCID')
    if links:
        # The indexed final journal paper must be the exact AJPC source.
        # Never exempt a generic UpdateOf, text label, or unverified link.
        if (not identity_matches or 'journal article' not in types or 'preprint' in types
                or not normalized_doi(article.get('doi')).startswith('10.1016/j.ajpc.')
                or not all(verified_preprint(link, pmid, fetch_preprint) for link in links)):
            raise PublicationStatusError('PubMed update link is not a verified preprint-to-journal relationship; editorial review required')


def pubmed_check(pmid, article, email, api_key, require_identity=False):
    params = {'db':'pubmed','id':pmid,'retmode':'xml','tool':'ajpc-native-reader','email':email}
    if api_key:
        params['api_key'] = api_key
    def fetch_preprint(predecessor):
        return retrieve(EUTILS+'efetch.fcgi', 'PubMed linked preprint', {**params, 'id':predecessor}, api_key)
    check_record(retrieve(EUTILS+'efetch.fcgi', 'PubMed', params, api_key), pmid, article, require_identity, fetch_preprint)


def resolve_pmcid(article, email):
    pmcid = normalized_pmcid(article.get('pmcid'))
    if not re.fullmatch(r'PMC\d+', pmcid):
        raise PublicationStatusError('A valid PMCID is required for identifier resolution')
    params = {'ids':pmcid,'idtype':'pmcid','format':'xml','tool':'ajpc-native-reader','email':email}
    root = xml_record(retrieve(IDCONV, 'PMC identifier mapping', params), 'PMC identifier mapping')
    if root.tag != 'pmcids' or root.get('status') != 'ok':
        raise PublicationStatusError('PMC identifier mapping returned an unexpected response')
    records = root.findall('./record')
    matches = [record for record in records if normalized_pmcid(record.get('pmcid')) == pmcid]
    if len(matches) > 1 or (records and not matches and any(record.get('pmcid') for record in records)):
        raise PublicationStatusError('PMC identifier mapping returned conflicting article identities')
    if not matches:
        return ''
    record = matches[0]
    doi = normalized_doi(article.get('doi'))
    mapped_doi = normalized_doi(record.get('doi'))
    if doi and mapped_doi and doi != mapped_doi:
        raise PublicationStatusError('PMC identifier mapping DOI conflicts with the AJPC source')
    pmid = record.get('pmid', '')
    if pmid and not pmid.isdigit():
        raise PublicationStatusError('PMC identifier mapping returned an invalid PMID')
    return pmid


def resolve_doi(article, email, api_key):
    doi = normalized_doi(article.get('doi'))
    if not re.fullmatch(r'10\.\d{4,9}/[^\s]+', doi):
        raise PublicationStatusError('A valid DOI is required for publication-status fallback')
    params = {'db':'pubmed','term':doi+'[AID]','retmode':'json','retmax':2,'tool':'ajpc-native-reader','email':email}
    if api_key:
        params['api_key'] = api_key
    result = json_record(retrieve(EUTILS+'esearch.fcgi', 'PubMed DOI search', params, api_key), 'PubMed DOI search').get('esearchresult')
    if not isinstance(result, dict) or result.get('ERROR'):
        raise PublicationStatusError('PubMed DOI search returned an unexpected or error response')
    count, ids = result.get('count'), result.get('idlist')
    if not isinstance(count, str) or not count.isdigit() or not isinstance(ids, list):
        raise PublicationStatusError('PubMed DOI search returned invalid identifiers')
    errors = result.get('errorlist') or {}
    if not isinstance(errors, dict) or (errors and not (count == '0' and not ids and set(errors) == {'phrasesnotfound'})):
        raise PublicationStatusError('PubMed DOI search returned an error response')
    if count == '0' and ids == []:
        return ''
    if count != '1' or len(ids) != 1 or not isinstance(ids[0], str) or not ids[0].isdigit():
        raise PublicationStatusError('PubMed DOI search did not uniquely resolve the article')
    return ids[0]


def check_preserved_pmc(article, root):
    """Verify the exact imported, released JATS source, never arbitrary HTML."""
    pmcid = normalized_pmcid(article.get('pmcid'))
    expected = f'data/sources/{pmcid}.xml'
    if not re.fullmatch(r'data/sources/PMC\d+\.xml', expected) or article.get('sourceXml') != expected:
        raise PublicationStatusError('Fallback requires a preserved PMC source')
    try:
        raw = (Path(root) / expected).read_bytes()
    except OSError:
        raise PublicationStatusError('Preserved PMC source is unavailable') from None
    if hashlib.sha256(raw).hexdigest() != article.get('sourceXmlSha256'):
        raise PublicationStatusError('Preserved PMC source checksum mismatch')
    document = xml_record(raw, 'Preserved PMC source')
    nodes = [document] if document.tag == 'article' else document.findall('./article')
    if len(nodes) != 1:
        raise PublicationStatusError('Preserved PMC source must contain one article')
    node = nodes[0]
    meta = node.find('./front/article-meta')
    if meta is None:
        raise PublicationStatusError('Preserved PMC source has no publication metadata')
    ids = {n.get('pub-id-type'): text_of(n) for n in meta.findall('./article-id')}
    if (normalized_pmcid(ids.get('pmcid') or ids.get('pmc')) != pmcid or
            normalized_doi(ids.get('doi')) != normalized_doi(article.get('doi'))):
        raise PublicationStatusError('Preserved PMC source DOI or PMCID conflicts with the AJPC source')
    journal = node.find('./front/journal-meta')
    if journal is None or not (text_of(journal.find('./journal-title-group/journal-title')).lower() == JOURNAL or any(text_of(n) == ISSN for n in journal.findall('./issn'))):
        raise PublicationStatusError('Preserved PMC source is not identified as AJPC')
    flags = {text_of(n.find('./meta-name')):text_of(n.find('./meta-value')).lower() for n in meta.findall('.//custom-meta')}
    if any(flags.get(k) != v for k,v in {'pmc-status-live':'yes','pmc-status-released':'yes','pmc-status-embargo':'no','pmc-status-qastatus':'0'}.items()):
        raise PublicationStatusError('Preserved PMC source lacks confirmed live, released, non-embargoed status')
    if flagged(node.get('article-type')) or flagged(text_of(meta.find('./title-group/article-title')), TITLE_TERMS):
        raise PublicationStatusError('Preserved PMC article type or title requires editorial review')
    for link in meta.findall('.//related-article') + meta.findall('.//related-object'):
        if flagged(link.get('related-article-type') or link.get('related-object-type')):
            raise PublicationStatusError('Preserved PMC source has a correction, update, concern, or retraction link')


def crossref_message(data, kind):
    response = json_record(data, 'Crossref')
    message = response.get('message')
    if response.get('status') != 'ok' or response.get('message-type') != kind or not isinstance(message, dict):
        raise PublicationStatusError('Crossref returned an unexpected or error response')
    return message


def check_crossref(article):
    doi = normalized_doi(article.get('doi'))
    if not re.fullmatch(r'10\.1016/j\.ajpc\.[^\s]+', doi):
        raise PublicationStatusError('Crossref fallback requires an AJPC DOI')
    record = crossref_message(retrieve(CROSSREF+'/'+urllib.parse.quote(doi, safe='/'), 'Crossref DOI status'), 'work')
    if normalized_doi(record.get('DOI')) != doi or record.get('type') != 'journal-article':
        raise PublicationStatusError('Crossref DOI does not identify the AJPC journal article')
    if ISSN not in record.get('ISSN', []) and JOURNAL not in [str(t).strip().lower() for t in record.get('container-title', [])]:
        raise PublicationStatusError('Crossref journal identity does not match AJPC')
    if not any(isinstance(record.get(k), dict) and record[k].get('date-parts') for k in ('published','published-online','published-print','issued')):
        raise PublicationStatusError('Crossref does not report an article publication date')
    if record.get('update-to') or record.get('updated-by') or any(flagged(t, TITLE_TERMS) for t in record.get('title', [])):
        raise PublicationStatusError('Crossref reports a correction, update, concern, or retraction')
    relations = record.get('relation', {})
    if not isinstance(relations, dict) or any(flagged(key) and value for key,value in relations.items()):
        raise PublicationStatusError('Crossref publication relationship requires editorial review')
    # Reverse lookup includes notices deposited separately by publishers or
    # Retraction Watch. An empty/malformed result is not treated as success.
    updates = crossref_message(retrieve(CROSSREF, 'Crossref update notices', {'filter':'updates:'+doi,'rows':0}), 'work-list')
    count = updates.get('total-results')
    if type(count) is not int or count < 0:
        raise PublicationStatusError('Crossref update search did not return a valid count')
    if count:
        raise PublicationStatusError('Crossref lists a separate update notice requiring editorial review')


def verify_publication(article, root=ROOT):
    if flagged(article.get('articleType', '') + ' ' + article.get('title', ''), TITLE_TERMS):
        raise PublicationStatusError('This article type or title requires editorial review')
    email = os.environ.get('NCBI_EMAIL', '')
    if not email:
        raise PublicationStatusError('NCBI_EMAIL is required for publication-status checks')
    api_key = os.environ.get('NCBI_API_KEY')
    original = str(article.get('pmid') or '')
    checked = set()
    if original.isdigit():
        checked.add(original)
        try:
            pubmed_check(original, article, email, api_key)
            return 'pubmed:' + original
        except PublicationRecordMissing:
            pass
    # Resolve a missing or no-longer-returned PMID without altering article
    # metadata. A real PubMed flag or failure is never swallowed by fallback.
    for resolver in (lambda: resolve_pmcid(article, email), lambda: resolve_doi(article, email, api_key)):
        pmid = resolver()
        if not pmid or pmid in checked:
            continue
        checked.add(pmid)
        try:
            pubmed_check(pmid, article, email, api_key, require_identity=True)
            return 'pubmed-resolved:' + pmid
        except PublicationRecordMissing:
            pass
    check_preserved_pmc(article, root)
    check_crossref(article)
    return 'preserved-pmc+crossref'
