"""Does a heard text contain one of a list of phrases? Whole words for English, plain substring for Chinese."""

import re


def mentions(text: str, phrases: tuple[str, ...]) -> bool:
    lowered = text.lower()
    return any(_contains(lowered, phrase.lower()) for phrase in phrases)


def _contains(text: str, phrase: str) -> bool:
    if phrase.isascii():
        # "hi" must not match "this"; speech recognition may drop or add punctuation, so match on word edges.
        return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text) is not None
    return phrase in text  # Chinese has no spaces between words
