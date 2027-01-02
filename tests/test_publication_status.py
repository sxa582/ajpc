import importlib
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
status = importlib.import_module('publication_status')


class PublicationStatusTests(unittest.TestCase):
    def record(self, extra=''):
        return f'<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123</PMID><Article><PublicationTypeList><PublicationType>Journal Article</PublicationType></PublicationTypeList></Article>{extra}</MedlineCitation></PubmedArticle></PubmedArticleSet>'.encode()

    def test_accepts_unflagged_source(self):
        status.check_record(self.record(), '123')

    def test_blocks_retraction_correction_and_concern_links(self):
        for kind in ('RetractionIn', 'ErratumIn', 'ExpressionOfConcernIn', 'UpdateIn'):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                status.check_record(self.record(f'<CommentsCorrectionsList><CommentsCorrections RefType="{kind}"/></CommentsCorrectionsList>'), '123')

    def test_unknown_source_fails_closed(self):
        with self.assertRaises(ValueError):
            status.check_record(self.record(), '999')


class IdentifierFallbackTests(unittest.TestCase):
    DOI = '10.1016/j.ajpc.2026.102605'
    PMCID = 'PMC13931129'

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.article = {'pmcid':self.PMCID,'pmid':'','doi':self.DOI,'title':'A study of cardiovascular health','articleType':'Research Article','sourceXml':f'data/sources/{self.PMCID}.xml'}
        self.write_source()
        env = patch.dict(os.environ, {'NCBI_EMAIL':'test@example.org','NCBI_API_KEY':'test-only'})
        env.start()
        self.addCleanup(env.stop)

    def write_source(self, related='', live='yes', extra=''):
        raw = f'''<pmc-articleset><article article-type="research-article"><front><journal-meta><journal-title-group><journal-title>American Journal of Preventive Cardiology</journal-title></journal-title-group><issn>2666-6677</issn></journal-meta><article-meta><article-id pub-id-type="pmcid">{self.PMCID}</article-id><article-id pub-id-type="doi">{self.DOI}</article-id><title-group><article-title>A study of cardiovascular health</article-title></title-group>{related}<custom-meta-group><custom-meta><meta-name>pmc-status-qastatus</meta-name><meta-value>0</meta-value></custom-meta><custom-meta><meta-name>pmc-status-live</meta-name><meta-value>{live}</meta-value></custom-meta><custom-meta><meta-name>pmc-status-released</meta-name><meta-value>yes</meta-value></custom-meta><custom-meta><meta-name>pmc-status-embargo</meta-name><meta-value>no</meta-value></custom-meta></custom-meta-group>{extra}</article-meta></front></article></pmc-articleset>'''.encode()
        path = self.root / self.article['sourceXml']
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        self.article['sourceXmlSha256'] = hashlib.sha256(raw).hexdigest()

    def pubmed(self, pmid='123', doi=None, extra=''):
        doi = self.DOI if doi is None else doi
        return f'<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>{pmid}</PMID><Article><PublicationTypeList><PublicationType>Journal Article</PublicationType></PublicationTypeList></Article>{extra}</MedlineCitation><PubmedData><ArticleIdList><ArticleId IdType="doi">{doi}</ArticleId><ArticleId IdType="pmc">{self.PMCID}</ArticleId></ArticleIdList></PubmedData></PubmedArticle></PubmedArticleSet>'.encode()

    def mapping(self, pmid=''):
        return f'<pmcids status="ok"><record pmcid="{self.PMCID}" doi="{self.DOI}" pmid="{pmid}"/></pmcids>'.encode()

    def doi_search(self, count='0', ids=None, **extra):
        return json.dumps({'esearchresult':{'count':count,'idlist':ids or [],**extra}}).encode()

    def crossref(self, **extra):
        return json.dumps({'status':'ok','message-type':'work','message':{'DOI':self.DOI,'type':'journal-article','ISSN':['2666-6677'],'published':{'date-parts':[[2026,12,10]]},'title':['A study of cardiovascular health'],**extra}}).encode()

    def updates(self, count=0):
        return json.dumps({'status':'ok','message-type':'work-list','message':{'total-results':count}}).encode()

    def fallback(self, record=None, notices=None, search=None):
        return [self.mapping(), self.doi_search() if search is None else search, self.crossref() if record is None else record, self.updates() if notices is None else notices]

    def test_existing_pmid_uses_pubmed_and_never_fallbacks_on_flag(self):
        self.article['pmid'] = '123'
        with patch.object(status,'retrieve',return_value=self.pubmed()) as fetch:
            self.assertEqual(status.verify_publication(self.article,self.root),'pubmed:123')
            self.assertEqual(fetch.call_count,1)
        flagged = self.pubmed(extra='<CommentsCorrectionsList><CommentsCorrections RefType="RetractionIn"/></CommentsCorrectionsList>')
        with patch.object(status,'retrieve',return_value=flagged) as fetch, self.assertRaisesRegex(status.PublicationStatusError,'editorial review'):
            status.verify_publication(self.article,self.root)
        self.assertEqual(fetch.call_count,1)

    def preprint(self, pmid='456', kind='Preprint', extra=''):
        return f'<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>{pmid}</PMID><Article><PublicationTypeList><PublicationType>{kind}</PublicationType></PublicationTypeList></Article>{extra}</MedlineCitation></PubmedArticle></PubmedArticleSet>'.encode()

    def test_verified_preprint_update_does_not_block_final_article(self):
        self.article['pmid'] = '123'
        final = self.pubmed(extra='<CommentsCorrectionsList><CommentsCorrections RefType="UpdateOf"><PMID>456</PMID></CommentsCorrections></CommentsCorrectionsList>')
        prior = self.preprint(kind='Journal Article</PublicationType><PublicationType>Preprint',extra='<CommentsCorrectionsList><CommentsCorrections RefType="UpdateIn"><PMID>123</PMID></CommentsCorrections></CommentsCorrectionsList>')
        with patch.object(status,'retrieve',side_effect=[final,prior]) as fetch:
            self.assertEqual(status.verify_publication(self.article,self.root),'pubmed:123')
            self.assertEqual(fetch.call_args_list[1].args[2]['id'],'456')

    def test_preprint_exception_fails_closed_on_other_flags_ambiguous_or_unavailable_record(self):
        self.article['pmid'] = '123'
        final = self.pubmed(extra='<CommentsCorrectionsList><CommentsCorrections RefType="UpdateOf"><PMID>456</PMID></CommentsCorrections></CommentsCorrectionsList>')
        for prior in (self.preprint(kind='Journal Article'), self.preprint(), self.preprint(pmid='999'),
                      self.preprint(extra='<CommentsCorrectionsList><CommentsCorrections RefType="RetractionIn"><PMID>888</PMID></CommentsCorrections></CommentsCorrectionsList>'),
                      self.preprint(extra='<CommentsCorrectionsList><CommentsCorrections RefType="UpdateIn"><PMID>999</PMID></CommentsCorrections></CommentsCorrectionsList>'),
                      b'<PubmedArticleSet/>', status.PublicationStatusError('PubMed linked preprint request failed')):
            with self.subTest(prior=prior), patch.object(status,'retrieve',side_effect=[final,prior]), self.assertRaises(status.PublicationStatusError):
                status.verify_publication(self.article,self.root)
        flagged = self.pubmed(extra='<CommentsCorrectionsList><CommentsCorrections RefType="UpdateOf"><PMID>456</PMID></CommentsCorrections><CommentsCorrections RefType="ErratumIn"><PMID>888</PMID></CommentsCorrections></CommentsCorrectionsList>')
        with patch.object(status,'retrieve',return_value=flagged) as fetch, self.assertRaises(status.PublicationStatusError):
            status.verify_publication(self.article,self.root)
        self.assertEqual(fetch.call_count,1)

    def test_resolves_missing_pmid_from_pmc(self):
        with patch.object(status,'retrieve',side_effect=[self.mapping('123'),self.pubmed()]) as fetch:
            self.assertEqual(status.verify_publication(self.article,self.root),'pubmed-resolved:123')
        self.assertEqual(fetch.call_count,2)

    def test_resolves_missing_pmid_from_exact_doi_search(self):
        with patch.object(status,'retrieve',side_effect=[self.mapping(),self.doi_search('1',['123']),self.pubmed()]) as fetch:
            self.assertEqual(status.verify_publication(self.article,self.root),'pubmed-resolved:123')
            self.assertIn(self.DOI+'[AID]',fetch.call_args_list[1].args[2]['term'])

    def test_stale_catalogue_pmid_is_not_a_permanent_block(self):
        self.article['pmid'] = '999'
        with patch.object(status,'retrieve',side_effect=[b'<PubmedArticleSet/>',self.mapping('123'),self.pubmed()]):
            self.assertEqual(status.verify_publication(self.article,self.root),'pubmed-resolved:123')

    def test_valid_released_pmc_and_crossref_clear_not_yet_indexed_article(self):
        with patch.object(status,'retrieve',side_effect=self.fallback()) as fetch:
            self.assertEqual(status.verify_publication(self.article,self.root),'preserved-pmc+crossref')
            self.assertEqual(fetch.call_args_list[-1].args[2],{'filter':'updates:'+self.DOI,'rows':0})
        # PubMed can report a missing search phrase for an unindexed DOI.
        with patch.object(status,'retrieve',side_effect=self.fallback(search=self.doi_search(errorlist={'phrasesnotfound':[self.DOI]}))):
            self.assertEqual(status.verify_publication(self.article,self.root),'preserved-pmc+crossref')

    def test_crossref_blocks_direct_and_reverse_updates_and_missing_status(self):
        for record, notices in [(self.crossref(**{'updated-by':[{'DOI':'10.1/notice'}]}),None),(self.crossref(**{'update-to':[{'DOI':'10.1/paper'}]}),None),(None,self.updates(1)),(None,self.updates(None)),(b'{}',None),(self.crossref(DOI='10.1/other'),None)]:
            with self.subTest(record=record,notices=notices), patch.object(status,'retrieve',side_effect=self.fallback(record,notices)), self.assertRaises(status.PublicationStatusError):
                status.verify_publication(self.article,self.root)

    def test_fallback_requires_exact_released_pmc_source(self):
        for variant in ('checksum','embargo','retraction'):
            with self.subTest(variant=variant):
                self.write_source(live='no' if variant=='embargo' else 'yes',related='<related-article related-article-type="retraction"/>' if variant=='retraction' else '')
                if variant=='checksum':
                    self.article['sourceXmlSha256']='0'*64
                with patch.object(status,'retrieve',side_effect=self.fallback()) as fetch, self.assertRaises(status.PublicationStatusError):
                    status.verify_publication(self.article,self.root)
                self.assertEqual(fetch.call_count,2)

    def test_conflicting_or_ambiguous_identifiers_fail_closed(self):
        for responses in ([self.mapping('123'),self.pubmed(doi='10.1/other')],[self.mapping(),self.doi_search('2',['123','124'])]):
            with self.subTest(responses=responses), patch.object(status,'retrieve',side_effect=responses), self.assertRaises(status.PublicationStatusError):
                status.verify_publication(self.article,self.root)

    def test_network_failure_or_malformed_pubmed_response_does_not_fallback(self):
        self.article['pmid']='123'
        for failure in (status.PublicationStatusError('PubMed request failed'),None):
            with patch.object(status,'retrieve',side_effect=failure,return_value=b'<error>unavailable</error>') as fetch, self.assertRaises(status.PublicationStatusError):
                status.verify_publication(self.article,self.root)
            self.assertEqual(fetch.call_count,1)
