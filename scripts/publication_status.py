"""Check PubMed publication status before automated scientific summaries."""
import os
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from ncbi_http import request_bytes

BLOCKED_LINKS = {'RetractionIn', 'RetractionOf', 'ExpressionOfConcernIn', 'ExpressionOfConcernFor', 'ErratumIn', 'ErratumFor', 'UpdateIn', 'UpdateOf', 'CorrectedandRepublishedIn', 'CorrectedandRepublishedFrom', 'RetractedandRepublishedIn', 'RetractedandRepublishedFrom'}


def check_record(xml_bytes, pmid):
    root = ET.fromstring(xml_bytes)
    record = next((record for record in root.findall('.//PubmedArticle')
                   if record.findtext('./MedlineCitation/PMID') == str(pmid)), None)
    if record is None:
        raise ValueError('Publication status could not be verified for the source PMID')
    types = [''.join(node.itertext()).lower() for node in record.findall('.//PublicationType')]
    if any('retract' in value or 'expression of concern' in value or 'published erratum' in value for value in types):
        raise ValueError('Publication is flagged for a retraction, concern, or correction')
    if any(node.get('RefType') in BLOCKED_LINKS for node in record.findall('.//CommentsCorrections')):
        raise ValueError('Publication has a correction, update, concern, or retraction requiring editorial review')


def verify_publication(article):
    pmid = str(article.get('pmid', ''))
    if not pmid.isdigit():
        raise ValueError('A valid PMID is required for automated publication-status checks')
    if any(word in (article.get('articleType', '') + ' ' + article.get('title', '')).lower() for word in ('retract', 'expression of concern', 'erratum', 'corrigendum')):
        raise ValueError('This article type requires editorial review')
    email = os.environ.get('NCBI_EMAIL', '')
    if not email:
        raise ValueError('NCBI_EMAIL is required for publication-status checks')
    api_key = os.environ.get('NCBI_API_KEY')
    params = {'db': 'pubmed', 'id': pmid, 'retmode': 'xml', 'tool': 'ajpc-native-reader', 'email': email}
    if api_key:
        params['api_key'] = api_key
    request = urllib.request.Request('https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?' + urllib.parse.urlencode(params), headers={'User-Agent': f'AJPCNativeReader/1.0 ({email})'})
    check_record(request_bytes(request, api_key), pmid)
