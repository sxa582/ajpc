import importlib
import sys
import unittest
from pathlib import Path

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
