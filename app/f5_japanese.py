import unicodedata

def hiragana(text):
    from pykakasi import kakasi

    normalized = unicodedata.normalize("NFKC", text)
    reading = "".join(part["hira"] for part in kakasi().convert(normalized))
    # The checkpoint has only the katakana forms of these three sounds.
    return reading.translate(str.maketrans("ゔゕゖ", "ヴヵヶ"))
