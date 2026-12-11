"""Publish the two client case studies from the Word file.

The document stays outside the repository. Run inside the API container:

    python scripts/import_baav_cases.py --docx /tmp/cases.docx
    python scripts/import_baav_cases.py --docx /tmp/cases.docx --dry-run
"""

from __future__ import annotations

import argparse
import asyncio
import html
import re
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

CASE_RE = re.compile(r"^Разбор\s+(\d+)\.\s*(.+)$")
SECTION_RE = re.compile(r"^(\d+)\s+(пункт|этап)\s*:?\s*$", re.I)
OPEN_RE = re.compile(r"\s*\(Открытая часть.*?\)\s*")
AUTHOR_RE = re.compile(r"^Анжелика Вайт\s*,?\s*основатель", re.I)


@dataclass
class Block:
    text: str = ""
    bold: bool = False
    underlined: bool = False
    image: str | None = None


@dataclass
class Section:
    label: str
    blocks: list[Block] = field(default_factory=list)


@dataclass
class Case:
    number: int
    title: str
    outline: str = ""
    summary: str = ""
    sections: list[Section] = field(default_factory=list)
    cover: str | None = None
    author: str = "Анжелика Вайт, основатель и ведущий тренер BAAV"
    intro: list[str] = field(default_factory=list)


def _text_of(paragraph: str) -> str:
    parts = re.findall(r"<w:t[^>]*>(.*?)</w:t>", paragraph)
    raw = "".join(parts)
    raw = (
        raw.replace("&quot;", '"')
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&#39;", "'")
    )
    return re.sub(r"\s+", " ", raw).strip()


def parse_cases(docx_path: Path) -> tuple[str, list[Case], dict[str, bytes]]:
    with zipfile.ZipFile(docx_path) as archive:
        document = archive.read("word/document.xml").decode("utf-8")
        rels = archive.read("word/_rels/document.xml.rels").decode("utf-8")
        images = {
            name.split("/")[-1]: archive.read(name)
            for name in archive.namelist()
            if name.startswith("word/media/")
        }
    targets = dict(re.findall(r'Id="(rId\d+)"[^>]*Target="([^"]+)"', rels))
    category = "Работа с кожей"
    cases: list[Case] = []
    current: Case | None = None
    section: Section | None = None

    for paragraph in re.findall(r"<w:p[ >].*?</w:p>", document, flags=re.S):
        text = _text_of(paragraph)
        embeds = re.findall(r'r:embed="(rId\d+)"', paragraph)
        image = None
        if embeds:
            target = targets.get(embeds[0], "")
            image = target.split("/")[-1] or None
        if not text and image is None:
            continue
        if text.startswith("Категория разборов:"):
            category = text.split(":", 1)[1].strip() or category
            continue
        matched = CASE_RE.match(text)
        if matched:
            current = Case(number=int(matched.group(1)), title=matched.group(2).strip())
            cases.append(current)
            section = None
            continue
        if current is None:
            continue
        if re.search(r"обложка", text, re.I) and len(text) < 80:
            if image:
                current.cover = image
            elif section and section.blocks and section.blocks[-1].image and not section.blocks[-1].text:
                current.cover = section.blocks.pop().image
            continue
        if AUTHOR_RE.match(text):
            current.author = "Анжелика Вайт, основатель и ведущий тренер BAAV"
            continue
        marker = SECTION_RE.match(text)
        if marker:
            section = Section(label=f"{marker.group(1)} {marker.group(2).lower()}")
            current.sections.append(section)
            continue
        block = Block(
            text=OPEN_RE.sub("", text).replace("(подпись под фото)", "").strip(),
            bold='w:b w:val="1"' in paragraph or "<w:b/>" in paragraph,
            underlined='w:u w:val="single"' in paragraph,
            image=image,
        )
        if section is None:
            if block.text:
                current.intro.append(block.text)
            continue
        if not block.text and block.image is None:
            continue
        section.blocks.append(block)

    for case in cases:
        _finish_intro(case)
        if case.cover is None:
            raise SystemExit(f"У разбора {case.number} нет обложки")
    return category, cases, images


def _finish_intro(case: Case) -> None:
    intro = [part for part in case.intro if part]
    if case.number == 1 and len(intro) >= 3:
        case.outline = " ".join(intro[:2])
        case.summary = " ".join(intro[2:])
    elif intro:
        case.outline = ""
        case.summary = " ".join(intro)
    case.summary = case.summary.strip()
    case.outline = case.outline.strip()


def _is_heading(block: Block, first: bool) -> bool:
    if not block.text or block.image:
        return False
    if block.text == "Из практики BAAV":
        return True
    if first and not block.underlined:
        return True
    if not block.bold or block.underlined:
        return False
    if re.match(r"^(Шаг \d+|Ошибка\s*№)", block.text):
        return True
    if "." in block.text or ("," in block.text and block.text.endswith("?")):
        return False
    if len(block.text) <= 90 and not block.text.endswith("."):
        return True
    return False


def _is_list_item(block: Block, previous: str) -> bool:
    if not block.text or block.image or block.underlined or block.bold:
        return False
    if not previous.endswith(":"):
        return False
    return len(block.text) <= 80


def _merge_wraps(blocks: list[Block]) -> list[Block]:
    merged: list[Block] = []
    for block in blocks:
        previous = merged[-1] if merged else None
        if (
            previous
            and block.image is None
            and previous.image is None
            and block.underlined == previous.underlined
            and previous.text
            and block.text
            and not previous.text.endswith((".", "!", "?", ":", "»", "…"))
            and block.text[0].islower()
        ):
            previous.text = f"{previous.text} {block.text}"
            previous.bold = previous.bold and block.bold
            continue
        merged.append(block)
    return merged


def render_body(case: Case, urls: dict[str, str]) -> str:
    parts: list[str] = []
    for section in case.sections:
        parts.append(f"<h2>{html.escape(section.label)}</h2>")
        parts.extend(_render_blocks(_merge_wraps(section.blocks), urls))
    parts.append("<p><strong>Анжелика Вайт</strong><br>основатель и ведущий тренер BAAV</p>")
    return "".join(parts)


def _render_blocks(blocks: list[Block], urls: dict[str, str]) -> list[str]:
    parts: list[str] = []
    quote: list[str] = []
    items: list[str] = []
    previous = ""

    def flush_quote() -> None:
        if quote:
            parts.append("<blockquote>" + "".join(quote) + "</blockquote>")
            quote.clear()

    def flush_items() -> None:
        if items:
            parts.append("<ul>" + "".join(f"<li>{html.escape(item)}</li>" for item in items) + "</ul>")
            items.clear()

    first = True
    for block in blocks:
        heading = _is_heading(block, first and bool(block.text))
        if block.text:
            first = False
        if heading:
            flush_quote()
            flush_items()
            parts.append(f"<h3>{html.escape(block.text)}</h3>")
            previous = block.text
            continue
        if _is_list_item(block, previous):
            flush_quote()
            items.append(block.text.rstrip("."))
            continue
        flush_items()
        if block.image:
            flush_quote()
            url = urls.get(block.image, "")
            alt = block.text or "Иллюстрация к разбору"
            if url:
                parts.append(f'<p><img src="{url}" alt="{html.escape(alt)}"></p>')
            if block.text:
                parts.append(f"<p><em>{html.escape(block.text)}</em></p>")
            previous = block.text
            continue
        if block.underlined and block.text:
            quote.append(f"<p>{html.escape(block.text)}</p>")
        elif block.text:
            flush_quote()
            body = html.escape(block.text)
            if block.bold:
                body = f"<strong>{body}</strong>"
            parts.append(f"<p>{body}</p>")
        previous = block.text or previous
    flush_quote()
    flush_items()
    return parts


SLUGS = {
    1: "prizhivaemost-pigmenta",
    2: "igla-ostavlyaet-tochki",
}


def describe(category: str, cases: list[Case]) -> str:
    lines = [f"Категория: {category}"]
    for case in cases:
        lines.append(f"\n{case.number}. {case.title}")
        lines.append(f"  обложка: {case.cover}")
        lines.append(f"  подзаголовок: {case.outline[:140]}")
        lines.append(f"  открытый текст: {case.summary[:180]}")
        for section in case.sections:
            photos = sum(1 for block in section.blocks if block.image)
            quotes = sum(1 for block in section.blocks if block.underlined and block.text)
            lines.append(f"  {section.label}: {len(section.blocks)} абзацев, цитат {quotes}, фото {photos}")
    return "\n".join(lines)


async def publish(docx_path: Path) -> None:
    from sqlalchemy import delete, select

    from app.core.database import SessionFactory
    from app.models import Admin, Category, Material, MaterialMedia, StoredFile
    from app.services.sanitize import sanitize_html
    from app.services.timeutil import utcnow
    from app.storage.service import StorageService

    category_title, cases, images = parse_cases(docx_path)
    storage = StorageService()

    async with SessionFactory() as session:
        category = await session.scalar(select(Category).where(Category.slug == "kozha"))
        if category is None:
            last = await session.scalar(
                select(Category.sort_order).order_by(Category.sort_order.desc()).limit(1)
            )
            category = Category(
                slug="kozha",
                title=category_title,
                description="Подготовка кожи головы, приживаемость пигмента и тактика во время процедуры.",
                sort_order=(last or 0) + 1,
            )
            session.add(category)
            await session.flush()
        elif category.title != category_title:
            category.title = category_title

        admin_id = await session.scalar(select(Admin.id).limit(1))

        async def store(name: str, visibility: str):
            payload = images[name]
            existing = await session.scalar(
                select(StoredFile).where(
                    StoredFile.original_name == name, StoredFile.visibility == visibility
                )
            )
            if existing is not None:
                return existing
            meta = storage.save(payload, "image/png", name, visibility)
            row = StoredFile(**meta)
            session.add(row)
            await session.flush()
            return row

        for case in cases:
            cover = await store(case.cover or "", "public")
            needed = {block.image for section in case.sections for block in section.blocks if block.image}
            urls: dict[str, str] = {}
            stored_rows = []
            for name in needed:
                if name == case.cover:
                    urls[name] = f"/api/media/{cover.id}"
                    continue
                row = await store(name, "private")
                urls[name] = f"/api/media/{row.id}"
                stored_rows.append(row)
            body = sanitize_html(render_body(case, urls))
            slug = SLUGS[case.number]
            material = await session.scalar(select(Material).where(Material.slug == slug))
            if material is None:
                material = Material(
                    category_id=category.id,
                    created_by=admin_id,
                    slug=slug,
                    title=case.title[:200],
                    summary=case.summary,
                    content_outline=case.outline,
                    body_html=body,
                    status="published",
                    is_featured=case.number == 1,
                    published_at=utcnow(),
                    cover_file_id=cover.id,
                )
                session.add(material)
                await session.flush()
            else:
                material.category_id = category.id
                material.title = case.title[:200]
                material.summary = case.summary
                material.content_outline = case.outline
                material.body_html = body
                material.status = "published"
                material.cover_file_id = cover.id
                material.is_featured = case.number == 1
                if material.published_at is None:
                    material.published_at = utcnow()
                await session.execute(delete(MaterialMedia).where(MaterialMedia.material_id == material.id))
            for order, row in enumerate(stored_rows):
                session.add(
                    MaterialMedia(
                        material_id=material.id,
                        file_id=row.id,
                        kind="image",
                        sort_order=order,
                        caption="",
                    )
                )
            print(f"published {slug} {material.id} sections={body.count('<h2>')}")
        await session.commit()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--docx", required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    path = Path(args.docx)
    if args.dry_run:
        category, cases, _images = parse_cases(path)
        print(describe(category, cases))
        for case in cases:
            print("\n-----", case.title, "-----")
            print(
                render_body(
                    case,
                    {
                        name: f"/api/media/{name}"
                        for name in [
                            "image1.png",
                            "image2.png",
                            "image4.png",
                            "image5.png",
                            "image6.png",
                            "image7.png",
                            "image8.png",
                        ]
                    },
                )[:2500]
            )
        return
    asyncio.run(publish(path))


if __name__ == "__main__":
    main()
