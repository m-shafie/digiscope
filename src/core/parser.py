import re

FARSI_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")


def normalize_persian_text(text: str | None) -> str | None:
    if not text:
        return None
    text = text.translate(FARSI_DIGITS)
    text = re.sub(r"[ي]", "ی", text)
    text = re.sub(r"[ك]", "ک", text)
    return text.strip()
