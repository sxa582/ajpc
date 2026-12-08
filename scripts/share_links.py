"""Populate native article sharing links for generated pages."""
import html
import re
from urllib.parse import quote, urlencode, urlsplit, urlunsplit


def sharing_urls(title, url):
    parts = urlsplit(url)
    if parts.scheme not in ('https', 'http') or not parts.netloc or parts.username or parts.password:
        raise ValueError('Sharing requires a public HTTP(S) URL')
    canonical = urlunsplit((parts.scheme, parts.netloc, parts.path, '', ''))
    title = re.sub(r'\s+', ' ', title).strip()
    short = ''
    weight = 0
    for character in title:
        cost = 1 if ord(character) <= 0x10ff else 2
        if weight + cost > 230:
            short = (short.rsplit(' ', 1)[0] if ' ' in short else short).rstrip() + '…'
            break
        short += character
        weight += cost
    return {'email': 'mailto:?subject=' + quote(title, safe='') + '&body=' + quote(title + '\r\n\r\n' + canonical, safe=''),
            'x': 'https://x.com/intent/tweet?' + urlencode({'text': short, 'url': canonical}),
            'linkedin': 'https://www.linkedin.com/sharing/share-offsite/?' + urlencode({'url': canonical})}


def populate_sharing(document, title, url):
    for channel, href in sharing_urls(title, url).items():
        marker = f'data-share="{channel}" href="#"'
        if marker not in document:
            raise ValueError('Missing sharing control: ' + channel)
        document = document.replace(marker, f'data-share="{channel}" href="{html.escape(href, quote=True)}"', 1)
    return document.replace('id="articleShare" hidden', 'id="articleShare"', 1)
