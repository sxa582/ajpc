import importlib.util
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "import_pmc.py"
sys.path.insert(0, str(MODULE_PATH.parent))
SPEC = importlib.util.spec_from_file_location("import_pmc", MODULE_PATH)
import_pmc = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(import_pmc)


class ExtractLicenseTests(unittest.TestCase):
    def article(self, license_text: str) -> ET.Element:
        node = ET.Element("article")
        permissions = ET.SubElement(node, "permissions")
        license_node = ET.SubElement(permissions, "license")
        paragraph = ET.SubElement(license_node, "license-p")
        paragraph.text = license_text
        return node

    def test_accepts_plain_text_cc_by_url(self):
        license_data = import_pmc.extract_license(
            self.article(
                "This is an open access article under the CC BY license "
                "https://creativecommons.org/licenses/by/4.0/"
            )
        )
        self.assertEqual(license_data["name"], "CC BY 4.0")

    def test_accepts_cc_by_nc_for_confirmed_noncommercial_site(self):
        self.assertEqual(import_pmc.extract_license(self.article('https://creativecommons.org/licenses/by-nc/4.0/'))['name'], 'CC BY-NC 4.0')

    def test_accepts_cc_by_nc_nd_without_relabeling_its_terms(self):
        license_data = import_pmc.extract_license(self.article('https://creativecommons.org/licenses/by-nc-nd/4.0/'))
        self.assertEqual(license_data['name'], 'CC BY-NC-ND 4.0')
        self.assertEqual(license_data['url'], 'https://creativecommons.org/licenses/by-nc-nd/4.0/')

    def test_nc_licenses_are_rejected_if_noncommercial_confirmation_is_removed(self):
        with patch.object(import_pmc, 'site_is_noncommercial', return_value=False):
            for code in ('by-nc', 'by-nc-nd'):
                with self.subTest(code=code), self.assertRaises(PermissionError):
                    import_pmc.extract_license(self.article(f'https://creativecommons.org/licenses/{code}/4.0/'))

    def test_figure_license_cannot_override_article_license(self):
        article = self.article('All rights reserved.')
        figure = ET.SubElement(ET.SubElement(article, 'body'), 'fig')
        license_node = ET.SubElement(figure, 'license')
        license_node.text = 'https://creativecommons.org/licenses/by/4.0/'
        with self.assertRaises(PermissionError):
            import_pmc.extract_license(article)

    def test_rejects_hyphenated_noncommercial_text_and_spoofed_cc_domain(self):
        for value in ('Creative Commons Attribution-Non-Commercial license', 'https://fakecreativecommons.org/licenses/by/4.0/'):
            with self.subTest(value=value), self.assertRaises(PermissionError):
                import_pmc.extract_license(self.article(value))

    def test_unknown_license_versions_are_not_assumed_reusable(self):
        with self.assertRaises(PermissionError):
            import_pmc.extract_license(self.article('https://creativecommons.org/licenses/by-nc-nd/99.0/'))


class ParseSectionsTests(unittest.TestCase):
    def test_primary_abstract_is_preferred_to_preceding_author_highlights(self):
        article = ET.fromstring('<article><front><article-meta><abstract abstract-type="author-highlights"><title>Highlights</title><p>A highlight.</p></abstract><abstract><title>Abstract</title><sec><title>Methods</title><p>The complete study methods.</p></sec></abstract></article-meta></front></article>')
        abstract = import_pmc.extract_abstract(article)
        self.assertEqual(abstract, [{'html': '<strong>Methods:</strong> The complete study methods.'}])

    def test_keeps_direct_body_paragraphs_before_titled_sections(self):
        article = ET.fromstring(
            """
            <article>
              <body>
                <p>Main editorial paragraph one.</p>
                <p>Main editorial paragraph two.</p>
                <sec>
                  <title>Declaration of competing interest</title>
                  <p>No competing interests.</p>
                </sec>
              </body>
            </article>
            """
        )

        sections = import_pmc.parse_sections(article, "PMC123")

        self.assertEqual([section["title"] for section in sections], [
            "Article",
            "Declaration of competing interest",
        ])
        self.assertEqual(len(sections[0]["blocks"]), 2)
        self.assertIn("Main editorial paragraph one.", sections[0]["blocks"][0]["html"])

    def test_extracts_figures_and_tables_nested_in_paragraphs(self):
        article = ET.fromstring(
            """
            <article xmlns:xlink="http://www.w3.org/1999/xlink">
              <body><sec><title>Results</title>
                <p>Study results.
                  <fig><label>Fig. 1</label><caption><p>Outcome plot.</p></caption>
                    <graphic xlink:href="figure-1.jpg" />
                  </fig>
                  <table-wrap><label>Table 1</label><caption><p>Patient data.</p></caption>
                    <table><tr><th>Group</th><th>N</th></tr><tr><td>A</td><td>10</td></tr></table>
                  </table-wrap>
                </p>
              </sec></body>
            </article>
            """
        )

        blocks = import_pmc.parse_sections(article, "PMC123")[0]["blocks"]

        self.assertEqual([block["type"] for block in blocks], ["paragraph", "figure", "table"])
        self.assertNotIn("Outcome plot", blocks[0]["html"])
        self.assertEqual(blocks[1]["src"], "https://pmc.ncbi.nlm.nih.gov/articles/PMC123/bin/figure-1.jpg")
        self.assertIn("<table>", blocks[2]["html"])


class PmcImageUrlTests(unittest.TestCase):
    def test_extracts_current_cdn_url_by_filename(self):
        page_html = (
            '<img src="https://cdn.ncbi.nlm.nih.gov/pmc/blobs/de70/13330701/'
            '7b2903ef7d87/gr4.jpg" />'
        )

        urls = import_pmc.extract_pmc_image_urls(page_html)

        self.assertEqual(
            urls["gr4.jpg"],
            "https://cdn.ncbi.nlm.nih.gov/pmc/blobs/de70/13330701/7b2903ef7d87/gr4.jpg",
        )


if __name__ == "__main__":
    unittest.main()
