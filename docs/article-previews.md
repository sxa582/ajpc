# Article previews and journal information

Each indexed paper has a static `article-PMC….html` URL. Its initial HTML includes the source title, abstract preview, authors, publication date, DOI, citation tags, canonical URL, Open Graph/Twitter metadata, and ScholarlyArticle JSON-LD. These pages use the existing native reader, with original source documents, figures, and rights notices. The static abstract fallback remains readable without JavaScript.

`article.html?pmcid=…` bookmarks still load the reader. After a successful load, the browser address moves to the corresponding static page, retaining the library return context and section fragment. All catalogue links and sitemap article entries use the static URLs. No generated medical text or paid API is used for metadata.

Run `python scripts/build_article_pages.py` after article imports or shared article-template edits. `article.html` is the shared template. The daily PMC workflow runs the builder, validates its output, and commits generated page additions/removals alongside the imported data. Source exclusions also retire their generated pages. Empty collections and duplicate identifiers fail before publication.

The shared favicon is `assets/favicon.svg`. Contact and policy links are available in the Journal menu and footer, with verified ASPC contact resources, Editorial Manager, and Elsevier publishing-policy links on About. The October 2026 cover is explicitly labeled as a previous issue. The publication-timing graphic is dated as a snapshot added December 8, 2026, with a link to current ScienceDirect insights. This date is not a claim that the publisher's figures were independently reverified on that day.
