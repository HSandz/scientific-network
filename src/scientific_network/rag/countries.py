"""Country display names for ISO 3166-1 alpha-2 codes.

Source: Debian iso-codes iso_3166-1.json (https://salsa.debian.org/iso-codes-team/iso-codes).
Common display names and English and Vietnamese aliases are listed separately.
"""

from collections.abc import Iterator
import re

COUNTRY_NAMES = {
    'AD': 'Andorra', 'AE': 'United Arab Emirates', 'AF': 'Afghanistan',
    'AG': 'Antigua and Barbuda', 'AI': 'Anguilla', 'AL': 'Albania',
    'AM': 'Armenia', 'AO': 'Angola', 'AQ': 'Antarctica',
    'AR': 'Argentina', 'AS': 'American Samoa', 'AT': 'Austria',
    'AU': 'Australia', 'AW': 'Aruba', 'AX': 'Åland Islands',
    'AZ': 'Azerbaijan', 'BA': 'Bosnia and Herzegovina', 'BB': 'Barbados',
    'BD': 'Bangladesh', 'BE': 'Belgium', 'BF': 'Burkina Faso',
    'BG': 'Bulgaria', 'BH': 'Bahrain', 'BI': 'Burundi',
    'BJ': 'Benin', 'BL': 'Saint Barthélemy', 'BM': 'Bermuda',
    'BN': 'Brunei Darussalam', 'BO': 'Bolivia, Plurinational State of', 'BQ': 'Bonaire, Sint Eustatius and Saba',
    'BR': 'Brazil', 'BS': 'Bahamas', 'BT': 'Bhutan',
    'BV': 'Bouvet Island', 'BW': 'Botswana', 'BY': 'Belarus',
    'BZ': 'Belize', 'CA': 'Canada', 'CC': 'Cocos (Keeling) Islands',
    'CD': 'Congo, The Democratic Republic of the', 'CF': 'Central African Republic', 'CG': 'Congo',
    'CH': 'Switzerland', 'CI': "Côte d'Ivoire", 'CK': 'Cook Islands',
    'CL': 'Chile', 'CM': 'Cameroon', 'CN': 'China',
    'CO': 'Colombia', 'CR': 'Costa Rica', 'CU': 'Cuba',
    'CV': 'Cabo Verde', 'CW': 'Curaçao', 'CX': 'Christmas Island',
    'CY': 'Cyprus', 'CZ': 'Czechia', 'DE': 'Germany',
    'DJ': 'Djibouti', 'DK': 'Denmark', 'DM': 'Dominica',
    'DO': 'Dominican Republic', 'DZ': 'Algeria', 'EC': 'Ecuador',
    'EE': 'Estonia', 'EG': 'Egypt', 'EH': 'Western Sahara',
    'ER': 'Eritrea', 'ES': 'Spain', 'ET': 'Ethiopia',
    'FI': 'Finland', 'FJ': 'Fiji', 'FK': 'Falkland Islands (Malvinas)',
    'FM': 'Micronesia, Federated States of', 'FO': 'Faroe Islands', 'FR': 'France',
    'GA': 'Gabon', 'GB': 'United Kingdom', 'GD': 'Grenada',
    'GE': 'Georgia', 'GF': 'French Guiana', 'GG': 'Guernsey',
    'GH': 'Ghana', 'GI': 'Gibraltar', 'GL': 'Greenland',
    'GM': 'Gambia', 'GN': 'Guinea', 'GP': 'Guadeloupe',
    'GQ': 'Equatorial Guinea', 'GR': 'Greece', 'GS': 'South Georgia and the South Sandwich Islands',
    'GT': 'Guatemala', 'GU': 'Guam', 'GW': 'Guinea-Bissau',
    'GY': 'Guyana', 'HK': 'Hong Kong', 'HM': 'Heard Island and McDonald Islands',
    'HN': 'Honduras', 'HR': 'Croatia', 'HT': 'Haiti',
    'HU': 'Hungary', 'ID': 'Indonesia', 'IE': 'Ireland',
    'IL': 'Israel', 'IM': 'Isle of Man', 'IN': 'India',
    'IO': 'British Indian Ocean Territory', 'IQ': 'Iraq', 'IR': 'Iran',
    'IS': 'Iceland', 'IT': 'Italy', 'JE': 'Jersey',
    'JM': 'Jamaica', 'JO': 'Jordan', 'JP': 'Japan',
    'KE': 'Kenya', 'KG': 'Kyrgyzstan', 'KH': 'Cambodia',
    'KI': 'Kiribati', 'KM': 'Comoros', 'KN': 'Saint Kitts and Nevis',
    'KP': "Korea, Democratic People's Republic of", 'KR': 'South Korea', 'KW': 'Kuwait',
    'KY': 'Cayman Islands', 'KZ': 'Kazakhstan', 'LA': "Lao People's Democratic Republic",
    'LB': 'Lebanon', 'LC': 'Saint Lucia', 'LI': 'Liechtenstein',
    'LK': 'Sri Lanka', 'LR': 'Liberia', 'LS': 'Lesotho',
    'LT': 'Lithuania', 'LU': 'Luxembourg', 'LV': 'Latvia',
    'LY': 'Libya', 'MA': 'Morocco', 'MC': 'Monaco',
    'MD': 'Moldova, Republic of', 'ME': 'Montenegro', 'MF': 'Saint Martin (French part)',
    'MG': 'Madagascar', 'MH': 'Marshall Islands', 'MK': 'North Macedonia',
    'ML': 'Mali', 'MM': 'Myanmar', 'MN': 'Mongolia',
    'MO': 'Macao', 'MP': 'Northern Mariana Islands', 'MQ': 'Martinique',
    'MR': 'Mauritania', 'MS': 'Montserrat', 'MT': 'Malta',
    'MU': 'Mauritius', 'MV': 'Maldives', 'MW': 'Malawi',
    'MX': 'Mexico', 'MY': 'Malaysia', 'MZ': 'Mozambique',
    'NA': 'Namibia', 'NC': 'New Caledonia', 'NE': 'Niger',
    'NF': 'Norfolk Island', 'NG': 'Nigeria', 'NI': 'Nicaragua',
    'NL': 'Netherlands', 'NO': 'Norway', 'NP': 'Nepal',
    'NR': 'Nauru', 'NU': 'Niue', 'NZ': 'New Zealand',
    'OM': 'Oman', 'PA': 'Panama', 'PE': 'Peru',
    'PF': 'French Polynesia', 'PG': 'Papua New Guinea', 'PH': 'Philippines',
    'PK': 'Pakistan', 'PL': 'Poland', 'PM': 'Saint Pierre and Miquelon',
    'PN': 'Pitcairn', 'PR': 'Puerto Rico', 'PS': 'Palestine, State of',
    'PT': 'Portugal', 'PW': 'Palau', 'PY': 'Paraguay',
    'QA': 'Qatar', 'RE': 'Réunion', 'RO': 'Romania',
    'RS': 'Serbia', 'RU': 'Russian Federation', 'RW': 'Rwanda',
    'SA': 'Saudi Arabia', 'SB': 'Solomon Islands', 'SC': 'Seychelles',
    'SD': 'Sudan', 'SE': 'Sweden', 'SG': 'Singapore',
    'SH': 'Saint Helena, Ascension and Tristan da Cunha', 'SI': 'Slovenia', 'SJ': 'Svalbard and Jan Mayen',
    'SK': 'Slovakia', 'SL': 'Sierra Leone', 'SM': 'San Marino',
    'SN': 'Senegal', 'SO': 'Somalia', 'SR': 'Suriname',
    'SS': 'South Sudan', 'ST': 'Sao Tome and Principe', 'SV': 'El Salvador',
    'SX': 'Sint Maarten (Dutch part)', 'SY': 'Syrian Arab Republic', 'SZ': 'Eswatini',
    'TC': 'Turks and Caicos Islands', 'TD': 'Chad', 'TF': 'French Southern Territories',
    'TG': 'Togo', 'TH': 'Thailand', 'TJ': 'Tajikistan',
    'TK': 'Tokelau', 'TL': 'Timor-Leste', 'TM': 'Turkmenistan',
    'TN': 'Tunisia', 'TO': 'Tonga', 'TR': 'Türkiye',
    'TT': 'Trinidad and Tobago', 'TV': 'Tuvalu', 'TW': 'Taiwan',
    'TZ': 'Tanzania, United Republic of', 'UA': 'Ukraine', 'UG': 'Uganda',
    'UM': 'United States Minor Outlying Islands', 'US': 'United States', 'UY': 'Uruguay',
    'UZ': 'Uzbekistan', 'VA': 'Holy See (Vatican City State)', 'VC': 'Saint Vincent and the Grenadines',
    'VE': 'Venezuela', 'VG': 'Virgin Islands, British', 'VI': 'Virgin Islands, U.S.',
    'VN': 'Vietnam', 'VU': 'Vanuatu', 'WF': 'Wallis and Futuna',
    'WS': 'Samoa', 'YE': 'Yemen', 'YT': 'Mayotte',
    'ZA': 'South Africa', 'ZM': 'Zambia', 'ZW': 'Zimbabwe',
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
    "nga": "RU", "hàn quốc": "KR", "nhật bản": "JP", "trung quốc": "CN",
    "hoa kỳ": "US", "mỹ": "US", "vương quốc anh": "GB", "nước anh": "GB",
    "đức": "DE", "nước pháp": "FR", "nước ý": "IT", "tây ban nha": "ES", "bồ đào nha": "PT",
    "hà lan": "NL", "thụy sĩ": "CH", "thụy điển": "SE", "ấn độ": "IN",
    "úc": "AU", "thái lan": "TH", "việt nam": "VN", "đài loan": "TW",
    "hồng kông": "HK", "bỉ": "BE", "đan mạch": "DK", "đông timor": "TL",
    "czech republic": "CZ", "russia": "RU", "republic of korea": "KR",
    **{name.casefold(): code for code, name in COUNTRY_NAMES.items()},
}
_MENTIONS = re.compile(r"(?<!\w)(?:" + "|".join(
    re.escape(name) for name in sorted(_ALIASES, key=len, reverse=True)
) + r")(?!\w)", re.IGNORECASE)


def country_code(name: str) -> str | None:
    text = name.strip()
    if text.startswith("country:") and text[8:].upper() in COUNTRY_NAMES:
        return text[8:].upper()
    if text in COUNTRY_NAMES and text not in _AMBIGUOUS_CODES:
        return text
    return _ALIASES.get(text.casefold())


# Short technology and ordinary-language tokens need an explicit country label.
_AMBIGUOUS_CODES = {
    "AI", "ML", "CV", "ID", "OR", "IT", "IN", "IS", "NO", "ME", "DO", "BY", "BE",
    "IR", "QA", "KG", "NL", "IE", "PR", "CL",
}
_CODE_MENTION = re.compile(
    r"(?i:\b(countr(?:y|ies)|quốc gia|from|in|từ|tại|ở)(?:\s*:\s*|\s+)(?:the\s+)?)"
    r"([A-Z]{2})(?![\w.])"
)
_AFTER_CODE = re.compile(r"(?:\s*,\s*|(?i:\s+(?:and|or|và|hoặc)\s+))([A-Z]{2})(?![\w.])")
_CODE_ADJECTIVE = re.compile(
    r"\b([A-Z]{2})(?i:\s+(?:affiliations?|organizations?|institutions?|universit(?:y|ies)|authors?|papers?)\b)"
)


def country_mentions(text: str) -> Iterator[tuple[int, str]]:
    for match in _MENTIONS.finditer(text):
        yield match.start(), _ALIASES[match.group().casefold()]
    for match in _CODE_MENTION.finditer(text):
        explicit = match[1].casefold() in {"country", "countries", "quốc gia"}
        if match[2] in COUNTRY_NAMES and (explicit or match[2] not in _AMBIGUOUS_CODES):
            yield match.start(2), match[2]
            end = match.end()
            while continuation := _AFTER_CODE.match(text, end):
                if continuation[1] in COUNTRY_NAMES and (explicit or continuation[1] not in _AMBIGUOUS_CODES):
                    yield continuation.start(1), continuation[1]
                end = continuation.end()
    for match in _CODE_ADJECTIVE.finditer(text):
        if match[1] in COUNTRY_NAMES and match[1] not in _AMBIGUOUS_CODES:
            yield match.start(1), match[1]
