"""Deterministic built-in greeting keywords. No AI or external service."""
from __future__ import annotations
import re
import unicodedata

_ROOTS = [
    'assalomu alaykum', 'assalom alaykum', 'assalomu aleykum', 'assalom aleykum',
    'as salomu alaykum', 'assalomu alaykum va rahmatulloh', 'assalomu alaykum va rohmatulloh',
    'va alaykum assalom', 'alaykum assalom', 'salom', 'salomlar', 'salom sizga',
    'salom hammaga', 'salom do‘stlar', "salom do'stlar", 'salom aka', 'salom opa',
    'salam', 'salam alaykum', 'salaam alaikum', 'salam aleikum', 'privet', 'привет',
    'здравствуйте', 'добрый день', 'доброе утро', 'добрый вечер', 'всем привет',
    'hello', 'hello there', 'hi', 'hey', 'good morning', 'good afternoon',
    'good evening', 'howdy', 'greetings', 'merhaba', 'selam', 'مرحبا', 'السلام عليكم',
    'bonjour', 'hola', 'ciao', 'namaste', 'добро пожаловать', 'xayrli tong',
    'xayrli kun', 'xayrli kech', 'yaxshimisiz', 'qalaysiz', 'qalesiz',
]
_ENDINGS = [' yaxshimisiz', ' qalaysiz', ' ishlar qalay', ' yaxshi yuribsizmi']
def normalize_greeting_text(value: str) -> str:
    value = unicodedata.normalize('NFKC', str(value or '')).casefold().replace('’', "'").replace('ʻ', "'")
    return re.sub(r'[^\w]+', ' ', value, flags=re.UNICODE).strip()


# Keep exactly 200 unique normalized phrases, in stable order. This prevents
# visually different apostrophes/punctuation from creating duplicate keys.
_values = []
_seen = set()
for candidate in [*_ROOTS, *(root + ending for root in _ROOTS for ending in _ENDINGS)]:
    normalized = normalize_greeting_text(candidate)
    if normalized and normalized not in _seen:
        _seen.add(normalized)
        _values.append(candidate)
    if len(_values) == 200:
        break
GREETING_KEYWORDS = tuple(_values)
_NORMALIZED = tuple(normalize_greeting_text(x) for x in GREETING_KEYWORDS)


def match_builtin_greeting(incoming_text: str) -> str | None:
    text = ' ' + normalize_greeting_text(incoming_text) + ' '
    for keyword, normalized in zip(GREETING_KEYWORDS, _NORMALIZED):
        if normalized and (' ' + normalized + ' ') in text:
            return keyword
    return None
