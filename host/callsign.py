"""v0.50.0: amateur radio callsign check and the language suggested by its ITU prefix (no Qt).

The suggestion is only a proposal: at the first start the user chooses the language by hand."""
import re

BASE = re.compile(r"^(?:[A-Z][A-Z0-9]{0,2}|[0-9][A-Z][A-Z0-9]?)[0-9][A-Z]{1,4}$")   # prefix (a letter) digit suffix
PLACEHOLDERS = re.compile(r"^(N[0-9]CALL|NOCALL|MYCALL|CALL|TEST[0-9]*)$")

# longest prefix wins; only the 12 languages of the program (anything else: English)
PREFIX_LANG = {
    "it": ("I",),
    "de": ("D", "OE", "HB", "HE", "DL"),
    "fr": ("F", "TM", "TK", "FY", "FM", "FG", "FR", "TO", "TX", "HB0X"),
    "es": ("EA", "EB", "EC", "ED", "EE", "EF", "EG", "EH", "AM", "AN", "AO", "LU", "LW", "AY", "AZ", "XE", "XF",
           "CE", "CA", "CB", "CC", "CD", "XQ", "XR", "CX", "CV", "CW", "HK", "HJ", "5J", "5K", "OA", "OB", "OC",
           "4T", "YV", "YW", "YX", "YY", "4M", "HC", "HD", "CP", "ZP", "TI", "TE", "HI", "YS", "HR", "HQ", "YN",
           "HP", "HO", "TG", "TD", "CO", "CM", "CL", "T4", "EA8", "EA6", "EA9"),
    "pt": ("CT", "CU", "CS", "CQ", "CR", "PP", "PQ", "PR", "PS", "PT", "PU", "PV", "PW", "PX", "PY", "ZV", "ZW",
           "ZX", "ZY", "ZZ", "D2", "D3", "C9", "D4", "J5", "S9", "4W"),
    "nl": ("PA", "PB", "PC", "PD", "PE", "PF", "PG", "PH", "PI", "ON", "OO", "OP", "OQ", "OR", "OS", "OT", "PJ"),
    "pl": ("SP", "SQ", "SN", "SO", "SR", "3Z", "HF"),
    "cs": ("OK", "OL"),
    "ru": ("R", "UA", "UB", "UC", "UD", "UE", "UF", "UG", "UH", "UI", "EU", "EV", "EW", "UN", "UO", "UP", "UQ",
           "EX", "EY", "EZ", "4K", "4J"),
    "ja": ("JA", "JB", "JC", "JD", "JE", "JF", "JG", "JH", "JI", "JJ", "JK", "JL", "JM", "JN", "JO", "JP", "JQ",
           "JR", "JS", "7J", "7K", "7L", "7M", "7N", "8J", "8K", "8L", "8M", "8N"),
    "zh": ("B", "BA", "BD", "BG", "BH", "BI", "BY", "BV", "BX", "VR", "XX9"),
}
_TABLE = sorted(((p, lang) for lang, ps in PREFIX_LANG.items() for p in ps), key=lambda x: -len(x[0]))


def normalize(text):
    return re.sub(r"\s+", "", str(text or "")).upper()


def base_of(call):
    """The home callsign of IQ7GC/P, HB9/IQ7GC, IQ7GC/QRP: the longest part that is a callsign."""
    parts = [p for p in normalize(call).split("/") if BASE.match(p)]
    return max(parts, key=len) if parts else ""


def valid(call):
    """A real-looking amateur callsign (also with /P, /M, a country prefix...), not a placeholder."""
    c = normalize(call)
    if not c or len(c) > 16 or not re.fullmatch(r"[A-Z0-9/]+", c):
        return False
    b = base_of(c)
    return bool(b) and not PLACEHOLDERS.match(b)


def language_for(call):
    """Language suggested by the prefix of the callsign actually used (HB9/IQ7GC -> the HB9 prefix: the user is
    abroad, but the home call is still IQ7GC: the home call decides)."""
    b = base_of(call)
    for prefix, lang in _TABLE:
        if b.startswith(prefix):
            return lang
    return "en"
