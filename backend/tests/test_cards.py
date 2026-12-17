import re

import pytest
from sqlalchemy import select

from app.content.case_translations import CASE_TRANSLATIONS, publish_case_translations
from app.core.database import SessionFactory
from app.models import Category, Material


def test_english_cases_keep_the_russian_structure():
    pigment = CASE_TRANSLATIONS["prizhivaemost-pigmenta"]
    needle = CASE_TRANSLATIONS["igla-ostavlyaet-tochki"]
    assert pigment["body_html"].count("<h2>") == 8
    assert needle["body_html"].count("<h2>") == 6
    assert "/api/media/" in pigment["body_html"]
    assert "Angelika Vait" in pigment["body_html"]
    assert "Angelika Vait" in needle["body_html"]
    assert not re.search(r"[А-Яа-яЁё]", pigment["body_html"])
    assert not re.search(r"[А-Яа-яЁё]", needle["body_html"])
    assert "Point 1" in pigment["body_html"]
    assert "Stage 8" in pigment["body_html"]


@pytest.mark.asyncio
async def test_english_search_and_closed_body(client):
    from tests.test_platform import admin_headers, make_category, user_headers

    admin = await admin_headers(client)
    user = await user_headers(client)
    category_id = await make_category(client, admin)
    created = await client.post(
        "/api/admin/materials",
        headers=admin,
        json={
            "title": "Русское название",
            "title_en": "Needle impression",
            "category_id": category_id,
            "summary": "Краткое русское описание материала для каталога.",
            "summary_en": "The needle leaves no impression on the first pass.",
            "content_outline": "Состав",
            "content_outline_en": "What to check",
            "body_html": "<p>Закрытый русский текст</p>",
            "body_html_en": "<p>Closed English body about serous oozing</p>",
            "tag_names": [],
        },
    )
    assert created.status_code == 200, created.text
    material_id = created.json()["id"]
    published = await client.post(
        f"/api/admin/materials/{material_id}/publish",
        headers=admin,
        json={"confirm_consent": True},
    )
    assert published.status_code == 200, published.text

    found = await client.get("/api/materials", headers=user, params={"q": "impression"})
    assert found.json()["total"] == 1
    hidden = await client.get(f"/api/materials/{material_id}", headers=user)
    assert hidden.json()["body_html"] is None
    assert hidden.json()["body_html_en"] is None
    assert hidden.json()["title_en"] == "Needle impression"
    leaked = await client.get("/api/materials", headers=user, params={"q": "oozing"})
    assert leaked.json()["total"] == 0


@pytest.mark.asyncio
async def test_startup_translation_does_not_replace_an_edit(client):
    async with SessionFactory() as session:
        category = await session.scalar(select(Category).where(Category.slug == "alopecia"))
        assert category is not None
        assert category.title_en == "Alopecias"
        session.add(
            Material(
                category_id=category.id,
                slug="prizhivaemost-pigmenta",
                title="Приживаемость пигмента",
                summary="Русский текст",
                body_html="<p>Русский</p>",
                status="published",
            )
        )
        await session.commit()

    async with SessionFactory() as session:
        await publish_case_translations(session)
        await session.commit()
        row = await session.scalar(select(Material).where(Material.slug == "prizhivaemost-pigmenta"))
        assert row.title_en == "Pigment retention"
        assert "Point 1" in row.body_html_en
        row.title_en = "Kept by the editor"
        await session.commit()

    async with SessionFactory() as session:
        await publish_case_translations(session)
        await session.commit()
        row = await session.scalar(select(Material).where(Material.slug == "prizhivaemost-pigmenta"))
        assert row.title_en == "Kept by the editor"
