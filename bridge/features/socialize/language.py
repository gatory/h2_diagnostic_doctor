"""Which language a text is in (picks the voice) and whether it's real words (filters ASR noise). From voice/chat.py."""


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
