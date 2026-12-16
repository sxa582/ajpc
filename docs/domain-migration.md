# AJPC custom domain — December 16, 2026

The AJPC journal site is hosted from `sxa582/ajpc` on GitHub Pages, with
`ajpcardio.com` as the canonical domain. `www.ajpcardio.com` redirects to the apex.
The existing DNS records already target GitHub Pages; no DNS change is needed.
`CNAME` and `config/site.json` must retain this domain. Article and congress
sharing pages, metadata, and the sitemap were regenerated for the new origin.

The former domain owner was `sxa582/ajpc_CI_template`. Its domain binding and
`CNAME` were removed after copying the original PowerPoint without modification.
Its source and original PowerPoint remain available in that repository.

## Unlisted template

- Download page: https://ajpcardio.com/central-illustration-template/
- Original direct download: https://ajpcardio.com/AJPC_Central_Illustration_Template.pptx

The download page is not linked in the journal navigation or sitemap and has a
`noindex, nofollow` robots directive. These are public, unlisted resources, not
password-protected resources. The direct PowerPoint path preserves existing links.

## Reproduce offline checks

```sh
python -m unittest discover -s tests -v
node --test tests/*.cjs
```

Before migration, all 114 Python checks and 38 JavaScript checks passed. A
separate diff review confirmed that edits to existing tracked files contain
only domain substitutions, and SHA-256 verification confirmed the unchanged
PowerPoint (`7d120eab9e57f2956f17c1663ce20af82cb6b849f284838f43cab585cd3c55f2`).

After publication, verify HTTPS on apex and www, article and congress sharing
URLs, stylesheet and JSON requests, the unlisted page, and a SHA-256 match
between the original PowerPoint and the file downloaded from the new domain.
