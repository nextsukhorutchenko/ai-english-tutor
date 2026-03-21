import json
import re
import urllib.error
import urllib.parse
import urllib.request


_DICT_API_TEMPLATE = "https://api.dictionaryapi.dev/api/v2/entries/en/{term}"
_DATAMUSE_API_TEMPLATE = "https://api.datamuse.com/words?sp={term}&md=r&max=1"
_TOKEN_RE = re.compile(r"[A-Za-z']+")
_ARPABET_TOKEN_RE = re.compile(r"^([A-Z]+)([0-2]?)$")
_ARPABET_TO_IPA = {
    "AA": "\u0251",
    "AE": "\u00e6",
    "AH": "\u028c",
    "AO": "\u0254",
    "AW": "a\u028a",
    "AY": "a\u026a",
    "B": "b",
    "CH": "t\u0283",
    "D": "d",
    "DH": "\u00f0",
    "EH": "\u025b",
    "ER": "\u025d",
    "EY": "e\u026a",
    "F": "f",
    "G": "\u0261",
    "HH": "h",
    "IH": "\u026a",
    "IY": "i",
    "JH": "d\u0292",
    "K": "k",
    "L": "l",
    "M": "m",
    "N": "n",
    "NG": "\u014b",
    "OW": "o\u028a",
    "OY": "\u0254\u026a",
    "P": "p",
    "R": "r",
    "S": "s",
    "SH": "\u0283",
    "T": "t",
    "TH": "\u03b8",
    "UH": "\u028a",
    "UW": "u",
    "V": "v",
    "W": "w",
    "Y": "j",
    "Z": "z",
    "ZH": "\u0292",
}
_PHRASE_STOPWORDS = {
    "a",
    "an",
    "and",
    "as",
    "at",
    "by",
    "for",
    "from",
    "in",
    "of",
    "on",
    "or",
    "the",
    "to",
    "with",
}


def _normalize_term(term: str) -> str:
    return re.sub(r"\s+", " ", str(term or "").strip().lower())


def _wrap_ipa(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if text.startswith("/") and text.endswith("/"):
        return text
    return f"/{text.strip('/')}/"


def _extract_phonetic(payload: object) -> str | None:
    if not isinstance(payload, list):
        return None

    for entry in payload:
        if isinstance(entry, dict):
            phonetic = _wrap_ipa(entry.get("phonetic", ""))
            if phonetic:
                return phonetic

            variants = entry.get("phonetics", [])
            if isinstance(variants, list):
                for variant in variants:
                    if isinstance(variant, dict):
                        text = _wrap_ipa(variant.get("text", ""))
                        if text:
                            return text
    return None


def _arpabet_to_ipa(pron: str) -> str | None:
    out: list[str] = []
    for raw_token in str(pron or "").strip().split():
        match = _ARPABET_TOKEN_RE.match(raw_token)
        if not match:
            continue
        symbol, stress = match.group(1), match.group(2)
        ipa = _ARPABET_TO_IPA.get(symbol)
        if not ipa:
            continue

        if symbol == "AH" and stress == "0":
            ipa = "\u0259"
        if symbol == "ER" and stress == "0":
            ipa = "\u025a"

        if stress == "1":
            ipa = "\u02c8" + ipa
        elif stress == "2":
            ipa = "\u02cc" + ipa
        out.append(ipa)

    if not out:
        return None
    return _wrap_ipa("".join(out))


def _fetch_datamuse_phonetic(word: str, timeout_seconds: float = 8.0) -> str | None:
    normalized = _normalize_term(word)
    if not normalized:
        return None

    url = _DATAMUSE_API_TEMPLATE.format(term=urllib.parse.quote(normalized))
    req = urllib.request.Request(url=url, headers={"User-Agent": "ai-english-tutor/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return None

    if not isinstance(payload, list) or not payload:
        return None

    first = payload[0] if isinstance(payload[0], dict) else {}
    tags = first.get("tags", [])
    if not isinstance(tags, list):
        return None

    for tag in tags:
        if isinstance(tag, str) and tag.startswith("pron:"):
            pron = tag.split("pron:", 1)[1].strip()
            converted = _arpabet_to_ipa(pron)
            if converted:
                return converted
    return None


def fetch_word_phonetic(word: str, timeout_seconds: float = 8.0) -> str | None:
    normalized = _normalize_term(word)
    if not normalized:
        return None

    url = _DICT_API_TEMPLATE.format(term=urllib.parse.quote(normalized))
    req = urllib.request.Request(url=url, headers={"User-Agent": "ai-english-tutor/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as response:
            payload = json.loads(response.read().decode("utf-8"))
        from_dict = _extract_phonetic(payload)
        if from_dict:
            return from_dict
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        pass

    return _fetch_datamuse_phonetic(normalized, timeout_seconds=timeout_seconds)


def fetch_phonetic(term: str, timeout_seconds: float = 8.0) -> str | None:
    normalized = _normalize_term(term)
    if not normalized:
        return None

    direct = fetch_word_phonetic(normalized, timeout_seconds=timeout_seconds)
    if direct:
        return direct

    tokens = _TOKEN_RE.findall(normalized)
    if len(tokens) <= 1:
        return None

    token_phonetics: list[str] = []
    for token in tokens:
        if token in _PHRASE_STOPWORDS:
            continue
        token_phonetic = fetch_word_phonetic(token, timeout_seconds=timeout_seconds)
        if token_phonetic:
            token_phonetics.append(token_phonetic)

    if not token_phonetics:
        return None
    return " ".join(token_phonetics)
