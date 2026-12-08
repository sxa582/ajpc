# ASPC congress abstracts

The separate `aspc-abstracts.html` collection contains 175 abstracts from the ASPC 2025 Congress on CVD Prevention, August 1–3, Boston, MA: 152 scientific abstracts and 23 case reports. Find it in the Journal menu and footer. The PMC article catalogue and search are independent.

The owner supplied `Abstracts from the ASPC 2025 Congress on CVD Prevention_DRAFT_20250807.docx`. Its SHA-256 is recorded in `data/aspc/2025/manifest.json`. The source document is retained locally rather than distributed in the repository. Authors' supplied correspondence details remain part of the abstract text.

The importer preserves the supplied text, line breaks, superscripts, subscripts, tables with merged cells, and exact embedded image bytes. It checks text conservation separately for every abstract before writing the collection. Four abstracts have no therapeutic area in the source and remain unspecified. This import does not assign journal article identifiers, DOIs, publication licences, or peer review status to the congress abstracts.

To repeat this specific import, use Python with lxml and Pillow:

```powershell
python scripts/import_aspc_abstracts.py 'PATH_TO_SOURCE.docx'
python scripts/build_aspc_pages.py
python -m unittest discover -s tests -v
```

The importer is intentionally scoped to this reviewed 2025 collection. A different year or changed collection must be reviewed before changing its count and path checks. Keep the source frozen while importing. The manifest records the source hash and media hashes; each abstract JSON records the source text hash. Unsupported source structures fail rather than silently dropping scientific content.

`data/aspc/2025/index.json` powers title, author, number, therapeutic area, and full text search. Static `aspc/2025/*.html` pages remain readable without JavaScript. The complete linked directory is also available without JavaScript. `templates/aspc-abstract.html` controls reader navigation; rebuild the static pages after editing it. Daily PMC sitemap generation includes this collection and all abstract URLs.
