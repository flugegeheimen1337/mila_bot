"""Replace visible text in case HTML and keep tags, links and image addresses."""

from html import escape
from html.parser import HTMLParser


class _Rewriter(HTMLParser):
    def __init__(self, texts: list[str], alts: dict[str, str]):
        super().__init__(convert_charrefs=True)
        self.texts = texts
        self.alts = alts
        self.index = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.parts.append(self._tag(tag, attrs))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.parts.append(self._tag(tag, attrs, close=True))

    def handle_endtag(self, tag: str) -> None:
        self.parts.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if not data.strip():
            self.parts.append(data)
            return
        if self.index >= len(self.texts):
            raise ValueError("translation is shorter than the Russian card")
        lead = data[: len(data) - len(data.lstrip())]
        trail = data[len(data.rstrip()) :]
        self.parts.append(f"{lead}{escape(self.texts[self.index])}{trail}")
        self.index += 1

    def _tag(self, tag: str, attrs: list[tuple[str, str | None]], close: bool = False) -> str:
        rendered = []
        for key, value in attrs:
            if value is None:
                rendered.append(key)
                continue
            if key == "alt" and value in self.alts:
                value = self.alts[value]
            rendered.append(f'{key}="{escape(value, quote=True)}"')
        body = " " + " ".join(rendered) if rendered else ""
        return f"<{tag}{body}{' /' if close else ''}>"


def translate_html(html: str, texts: list[str], alts: dict[str, str] | None = None) -> str:
    writer = _Rewriter(texts, alts or {})
    writer.feed(html)
    writer.close()
    if writer.index != len(texts):
        raise ValueError(f"translation has {len(texts)} lines, the card used {writer.index}")
    return "".join(writer.parts)
