"""License rules for this site's confirmed noncommercial use."""
import json
import re
from pathlib import Path
from urllib.parse import urlparse

SITE_CONFIG = Path(__file__).resolve().parents[1] / 'config/site.json'


def license_code(url):
    parsed = urlparse(str(url or ''))
    match = re.fullmatch(r'/licenses/(by|by-nc|by-nc-nd)/(3\.0|4\.0)/?', parsed.path.lower())
    if parsed.scheme.lower() not in {'http', 'https'} or parsed.hostname not in {'creativecommons.org', 'www.creativecommons.org'} or not match:
        return None
    return match.group(1), match.group(2)


def site_is_noncommercial():
    return json.loads(SITE_CONFIG.read_text(encoding='utf-8')).get('noncommercial') is True


def requires_source_document(article):
    parsed = license_code(article.get('licenseUrl'))
    return bool(parsed and parsed[0] in {'by-nc', 'by-nc-nd'})


def allows_automated_briefing(article):
    parsed = license_code(article.get('licenseUrl'))
    return bool(parsed and parsed[0] == 'by')
