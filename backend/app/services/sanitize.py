"""Sanitize rich text from the admin editor before it is stored or rendered."""

import re

import bleach

ALLOWED_TAGS = [
    "p",
    "br",
    "h2",
    "h3",
    "h4",
    "ul",
    "ol",
    "li",
    "strong",
    "em",
    "b",
    "i",
    "blockquote",
    "a",
    "img",
]
ALLOWED_ATTRIBUTES = {
    "a": ["href", "title"],
    "img": ["src", "alt"],
}
ALLOWED_PROTOCOLS = ["http", "https", "mailto"]
_MEDIA_SRC = re.compile(r"^/api/media/[0-9a-fA-F-]{36}(/thumb)?$")


def _keep_safe_images(html: str) -> str:
    def replace(match: re.Match[str]) -> str:
        src_match = re.search(r'src="([^"]*)"', match.group(0))
        if src_match and _MEDIA_SRC.match(src_match.group(1)):
            return match.group(0)
        return ""

    return re.sub(r"<img\b[^>]*>", replace, html)


def sanitize_html(value: str) -> str:
    cleaned = bleach.clean(
        value or "",
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        protocols=ALLOWED_PROTOCOLS,
        strip=True,
    )
    cleaned = _keep_safe_images(cleaned)
    cleaned = re.sub(
        r"<a ",
        '<a rel="noopener noreferrer" target="_blank" ',
        cleaned,
    )
    return cleaned.strip()
