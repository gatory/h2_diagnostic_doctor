"""Which language a text is in (picks the voice) and whether it's real words (filters ASR noise). From voice/chat.py.
Also where a sentence ends, so speech can start before a reply is complete."""

import re

# English ends need a space after them ("3.5" isn't one); Chinese has none. "Dr. Smith" is one sentence.
_SENTENCE_END = re.compile(r"(?<!\bDr\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bMrs\.)(?<=[.!?])\s+|(?<=[。！？])")


def is_han(c: str) -> bool:
    """A Chinese character (CJK unified ideograph)."""
    return "一" <= c <= "鿿"


def count_letters(text: str) -> tuple[int, int]:
    """(latin letters, Chinese characters) in `text`."""
    return sum(c.isascii() and c.isalpha() for c in text), sum(is_han(c) for c in text)


def language_of(text: str) -> str:
    """"zh" if `text` is mostly Chinese, else "en"."""
    latin, han = count_letters(text)
    return "zh" if han > 0 and han >= latin / 3 else "en"  # a Chinese character carries about a word


def split_sentences(text: str) -> list[str]:
    """The sentences of `text`; parts without a letter or digit are dropped."""
    return [part.strip() for part in _SENTENCE_END.split(text) if any(c.isalnum() for c in part)]


def take_sentences(text: str) -> tuple[list[str], str]:
    """(the finished sentences, the unfinished rest) of a text that is still being written."""
    ends = [match.end() for match in _SENTENCE_END.finditer(text)]
    if not ends:
        return [], text
    return split_sentences(text[:ends[-1]]), text[ends[-1]:]
