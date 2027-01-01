"""Required product details are determined by the contract, not a similarity score."""

import re
import unicodedata

_BRAND = re.compile(
    r"\b(?:puma|lotto|nike|adidas|reebok|asics|converse|vans|skechers|fila|"
    r"new balance|under armour|mizuno|samsung|apple|sony|lenovo|dell|asus|acer|hp)\b"
)
_MODEL = re.compile(r"\b[a-z]+-?\d+\w*(?:-\w+)*\b")
_SIZE = re.compile(
    r"\b(?:size|sz|cỡ|eu|us|uk)\s*[:\-]?\s*(\d+(?:[.,]\d+)?|x{0,4}[sl]|m|[2-5]xl)\b"
    r"|\b(x{0,4}[sl]|m|[2-5]xl)\b"
)
_COLOR = re.compile(
    r"\b(?:blue|red|white|black|green|yellow|orange|purple|pink|brown|gr[ae]y|"
    r"navy|beige|gold|silver|teal|cyan|magenta|violet|maroon|olive|cream|"
    r"đỏ|trắng|đen|xanh dương|xanh lá|xanh|vàng|cam|tím|hồng|nâu|xám|bạc)\b"
)


def normalize(text):
    text = " ".join(unicodedata.normalize("NFKC", text or "").casefold().split())
    text = re.sub(r"(?<=\d)\s+(?=(?:[kmgt]b|mhz|ghz|ml|mm|cm|kg|gbps)\b)", "", text)
    return re.sub(r"\bgrey\b", "gray", text)


def attributes(text):
    text = normalize(text)
    sizes = {(a or b).replace(",", ".") for a, b in _SIZE.findall(text)}
    models = {m.replace("-", "") for m in _MODEL.findall(_SIZE.sub(" ", text))}
    return [set(_BRAND.findall(text)), models, sizes, set(_COLOR.findall(text))]


def core(text):
    text = _SIZE.sub(" ", _COLOR.sub(" ", text))
    return re.sub(r"(?<=[a-z])-(?=\d)", "", text).strip()


def missing_detail(description, required):
    actual, expected = normalize(description), normalize(required)
    if not re.search(r"\w", actual) or actual in {"unknown", "n/a", "null", "none"}:
        return "description"
    if actual == expected:
        return None
    for name, pattern in (
        ("brand", _BRAND),
        ("model", _MODEL),
        ("size", _SIZE),
        ("color", _COLOR),
        ("capacity", re.compile(r"\b\d+(?:\.\d+)?[kmgt]b\b")),
        ("variant", re.compile(r"\b(?:pro|max|plus|ultra|mini|lite)\b")),
    ):
        left, right = actual, expected
        if name == "model":
            left, right = _SIZE.sub(" ", left), _SIZE.sub(" ", right)
        if pattern.search(right) and not pattern.search(left):
            return name
    if set(core(actual).split()) < set(core(expected).split()):
        return "description"
    return None


def missing_product(row, item):
    if item.sku and not (row.get("sku") or "").strip():
        return "sku"
    return missing_detail(row.get("description"), item.description)
