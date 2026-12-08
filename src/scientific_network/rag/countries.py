"""Country display names for the observed ISO 3166-1 alpha-2 codes.

Source: Debian iso-codes iso_3166-1.json (https://salsa.debian.org/iso-codes-team/iso-codes).
Common English display names and exact demonym aliases are listed separately.
"""

import re

COUNTRY_NAMES = {
    'AE': 'United Arab Emirates',
    'AR': 'Argentina',
    'AT': 'Austria',
    'AU': 'Australia',
    'BD': 'Bangladesh',
    'BE': 'Belgium',
    'BG': 'Bulgaria',
    'BH': 'Bahrain',
    'BR': 'Brazil',
    'CA': 'Canada',
    'CH': 'Switzerland',
    'CL': 'Chile',
    'CM': 'Cameroon',
    'CN': 'China',
    'CO': 'Colombia',
    'CY': 'Cyprus',
    'CZ': 'Czechia',
    'DE': 'Germany',
    'DK': 'Denmark',
    'DZ': 'Algeria',
    'EC': 'Ecuador',
    'EE': 'Estonia',
    'EG': 'Egypt',
    'ES': 'Spain',
    'FI': 'Finland',
    'FR': 'France',
    'GB': 'United Kingdom',
    'GR': 'Greece',
    'HK': 'Hong Kong',
    'HR': 'Croatia',
    'HU': 'Hungary',
    'IE': 'Ireland',
    'IL': 'Israel',
    'IN': 'India',
    'IR': 'Iran',
    'IS': 'Iceland',
    'IT': 'Italy',
    'JP': 'Japan',
    'KR': 'South Korea',
    'KY': 'Cayman Islands',
    'LK': 'Sri Lanka',
    'LU': 'Luxembourg',
    'MA': 'Morocco',
    'MO': 'Macao',
    'MX': 'Mexico',
    'MY': 'Malaysia',
    'NL': 'Netherlands',
    'NO': 'Norway',
    'NZ': 'New Zealand',
    'PF': 'French Polynesia',
    'PH': 'Philippines',
    'PK': 'Pakistan',
    'PL': 'Poland',
    'PT': 'Portugal',
    'QA': 'Qatar',
    'RO': 'Romania',
    'RU': 'Russian Federation',
    'RW': 'Rwanda',
    'SA': 'Saudi Arabia',
    'SE': 'Sweden',
    'SG': 'Singapore',
    'SK': 'Slovakia',
    'TH': 'Thailand',
    'TN': 'Tunisia',
    'TR': 'Türkiye',
    'TW': 'Taiwan',
    'US': 'United States',
    'UY': 'Uruguay',
    'VE': 'Venezuela',
    'VN': 'Vietnam',
    'ZA': 'South Africa',
}

_ALIASES = {
    "american": "US", "australian": "AU", "austrian": "AT", "belgian": "BE",
    "brazilian": "BR", "british": "GB", "canadian": "CA", "chinese": "CN",
    "czech": "CZ", "danish": "DK", "dutch": "NL", "finnish": "FI",
    "french": "FR", "german": "DE", "greek": "GR", "indian": "IN",
    "indonesian": "ID", "iranian": "IR", "irish": "IE", "israeli": "IL",
    "italian": "IT", "japanese": "JP", "malaysian": "MY", "mexican": "MX",
    "new zealand": "NZ", "norwegian": "NO", "polish": "PL", "portuguese": "PT",
    "russian": "RU", "singaporean": "SG", "south korean": "KR", "spanish": "ES",
    "swedish": "SE", "swiss": "CH", "taiwanese": "TW", "thai": "TH",
    "turkish": "TR", "united states of america": "US", "vietnamese": "VN",
    "u.s.": "US", "u.k.": "GB", "usa": "US", "uk": "GB",
    **{name.casefold(): code for code, name in COUNTRY_NAMES.items()},
}
_MENTIONS = re.compile(r"(?<!\w)(?:" + "|".join(
    re.escape(name) for name in sorted(_ALIASES, key=len, reverse=True)
) + r")(?!\w)", re.IGNORECASE)


def country_code(name: str) -> str | None:
    text = name.strip()
    if text.upper() in COUNTRY_NAMES and text.isupper():
        return text.upper()
    return _ALIASES.get(text.casefold())


def country_mentions(text: str):
    for match in _MENTIONS.finditer(text):
        yield match.group(), _ALIASES[match.group().casefold()]
