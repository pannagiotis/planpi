"""The encodings themselves are part of Python; see codecs."""
from codecs import CodecInfo


def normalize_encoding(name):
    return "_".join("".join([c if c.isalnum() or c == "." else " " for c in name]).split())


def search_function(name):
    import codecs
    try:
        return codecs.lookup(name)
    except LookupError:
        return None
