"""Reference data and a clearly fictional demo catalog.

Demo content is refused in production. It is not medical advice and contains no patient photos.
"""

import asyncio
from datetime import timedelta

from sqlalchemy import select

from app.content.case_translations import publish_case_translations
from app.core.config import get_settings
from app.core.database import SessionFactory
from app.models import (
    AppSetting,
    Category,
    Material,
    MaterialMedia,
    NotificationTemplate,
    PackageTemplate,
    Role,
    StoredFile,
    Tag,
    UserPackage,
)
from app.payments.service import confirm_mock, create_order
from app.services.auth_service import upsert_telegram_user
from app.services.balance import expire_due_packages, open_material
from app.services.settings_store import DEFAULTS, ensure_customer_content
from app.services.slug import slugify
from app.services.timeutil import utcnow
from app.storage.service import StorageService

TEMPLATES = [
    (
        "bot_start",
        "Старт",
        "Здравствуйте{name_part}!\n\n<b>{app_name}</b> — база знаний для мастеров SMP и трихологов. "
        "Открывайте разборы, покупайте пакеты и возвращайтесь к уже изученным материалам.",
    ),
    (
        "bot_help",
        "Помощь",
        "Как пользоваться базой:\n1. Откройте приложение.\n2. Купите пакет разборов.\n"
        "3. При первом открытии материала спишется один разбор.\n"
        "4. Купленные материалы останутся в библиотеке.\n\nПоддержка: {support}",
    ),
    (
        "bot_paysupport",
        "Оплата",
        "Если платёж прошёл, а пакет не появился, напишите в поддержку и укажите дату и сумму. "
        "Мы проверим платёж. Возврат неиспользованного остатка рассматривается отдельно. "
        "Уже открытые материалы автоматически не отзываются.\n\nПоддержка: {support}",
    ),
    ("bot_open_button", "Открыть базу знаний", "Кнопка запуска приложения"),
    ("bot_support_button", "Поддержка", "Кнопка связи с поддержкой"),
    (
        "notify_purchase",
        "Покупка",
        "Оплата получена.\n\nПакет «{package_title}»: {credits} на {duration}.\n"
        "Действует до {expires_at}.\nТекущий баланс: {balance}.",
    ),
    (
        "notify_expiry_7d",
        "За 7 дней",
        "Пакет «{package_title}» закончится {expires_at}. Неиспользованные разборы сгорят только в этом пакете. Остаток: {credits}.",
    ),
    (
        "notify_expiry_3d",
        "За 3 дня",
        "До окончания пакета «{package_title}» осталось 3 дня ({expires_at}). Остаток: {credits}.",
    ),
    (
        "notify_expiry_1d",
        "За 1 день",
        "Завтра заканчивается пакет «{package_title}» ({expires_at}). Остаток: {credits}.",
    ),
    (
        "notify_burn",
        "Сгорание остатка",
        "Срок пакета «{package_title}» истёк. Сгорело неиспользованных разборов: {burned}. Текущий баланс: {balance}.",
    ),
    (
        "notify_new_material",
        "Новый материал",
        "{first_name}, в базе новый материал: {material_title}.",
    ),
]

CATEGORIES = [
    ("Алопеции", "alopecia", "Учебные разборы состояний, при которых обсуждают плотность и рисунок."),
    ("После пересадки волос", "transplant", "Учебные заметки о работе рядом с пересаженными графтами."),
    ("Исправление SMP", "correction", "Учебные сценарии, где нужно скорректировать уже существующий рисунок."),
    ("Работа с рубцами", "scars", "Учебные карточки о визуальной работе с рубцовой тканью."),
    ("Сложные случаи", "complex", "Сборные учебные ситуации без привязки к реальному человеку."),
]
CHILDREN = [
    ("Гнездная алопеция", "alopecia-areata", "alopecia", "Учебная подборка про очаговые зоны."),
    ("Андрогенетическая", "androgenetic", "alopecia", "Учебная подборка про диффузное поредение."),
]
TOPICS = [
    ("Гнездная алопеция: учебный разбор плотности", "alopecia-areata", "очаг"),
    ("Эффект бритой головы на светлом учебном фоне", "alopecia", "плотность"),
    ("Загущение височной зоны", "androgenetic", "висок"),
    ("Линия роста в учебном протоколе", "androgenetic", "линия"),
    ("После пересадки: зона между графтами", "transplant", "графты"),
    ("Донорская зона, учебный фотопротокол", "transplant", "донор"),
    ("Слишком тёмный пигмент: учебная коррекция", "correction", "пигмент"),
    ("Асимметрия линии в учебном кейсе", "correction", "асимметрия"),
    ("Миграция пигмента на учебном фото", "correction", "миграция"),
    ("Холодный подтон, учебный подбор", "correction", "подтон"),
    ("Линейный рубец, учебная карточка", "scars", "рубец"),
    ("Широкий рубец и редкий рисунок", "scars", "рубец"),
    ("Неоднородный фон, сложный учебный случай", "complex", "фон"),
    ("Когда учебный протокол предлагает отказаться", "complex", "отказ"),
    ("Контрольный визит через месяц", "complex", "визит"),
    ("Фотопротокол до и после", "alopecia", "фотопротокол"),
    ("Ожидания клиента, учебный диалог", "complex", "ожидания"),
    ("Санитарный чек-лист рабочего места", "complex", "чек-лист"),
    ("Слишком частый штрих, учебные ошибки", "correction", "штрих"),
    ("Возрастной фон кожи, учебная заметка", "alopecia", "кожа"),
]


def _summary(title: str) -> str:
    text = (
        f"Демонстрационная карточка «{title}». В открытой части видно только учебное описание состава разбора. "
        "Здесь нет истории реального клиента, диагноза и назначения. Администратор заменит текст согласованным материалом. "
        "В полной версии будут описание случая, разбор действий мастера, рекомендации и чек-лист."
    )
    while len(text) < 340:
        text += " Текст специально вымышленный и нужен для проверки каталога."
    return text[:460]


def _body(title: str) -> str:
    disclaimer = (
        "<p><strong>Демонстрационный материал.</strong> Это не медицинская рекомендация и не описание реального клиента. "
        "Фотографии в карточке — графические заглушки.</p>"
    )
    sections = ["Показания", "Риски", "Тактика", "Ошибки", "Чек-лист"]
    chunks = [disclaimer]
    paragraph = (
        f"<p>Учебный абзац карточки «{title}». Здесь будет согласованный текст академии: что видно на фото, "
        "какие вопросы мастер задаёт до процедуры, как фиксирует ожидания и что выносит в чек-лист повторного визита. "
        "Демонстрационная версия повторяет структуру, но не содержит клинических указаний.</p>"
    )
    for section in sections:
        chunks.append(f"<h2>{section}</h2>")
        chunks.append(paragraph)
        chunks.append("<ul><li>Учебный пункт для замены</li><li>Отметка о согласии на публикацию</li><li>Ссылка на фотопротокол</li></ul>")
    chunks.append("<blockquote>Ключевой акцент появится здесь после редактуры.</blockquote>")
    html = "".join(chunks)
    while len(html) < 4200:
        html += paragraph
    return html


def _outline(title: str) -> str:
    return (
        f"В разборе «{title}»: учебное описание ситуации, комментарий к действиям мастера, "
        "короткий чек-лист и галерея графических заглушек."
    )


CATALOG = [
    ("Алопеции", "alopecia", "Разборы состояний, при которых обсуждают плотность и рисунок."),
    ("После пересадки волос", "transplant", "Работа рядом с пересаженными графтами."),
    ("Исправление SMP", "correction", "Коррекция уже существующего рисунка."),
    ("Работа с рубцами", "scars", "Визуальная работа с рубцовой тканью."),
    ("Сложные случаи", "complex", "Сборные ситуации."),
]

# Prices are the customer's confirmed ruble table. Stars stay 0 until a Stars price is given.
TARIFFS = [
    ("1 разбор", "Срок действия — 30 дней", 1, 69000, 0, 1, False, 1),
    ("3 разбора", "Срок действия — 30 дней", 3, 195000, 0, 1, False, 2),
    ("5 разборов", "Срок действия — 30 дней", 5, 310000, 0, 1, True, 3),
    ("10 разборов", "Срок действия — 60 дней", 10, 590000, 0, 2, False, 4),
    ("20 разборов", "Срок действия — 90 дней", 20, 1120000, 0, 3, False, 5),
]


async def bootstrap(session) -> None:
    for code, name in (("owner", "Владелец"), ("editor", "Редактор"), ("support", "Поддержка")):
        if await session.scalar(select(Role).where(Role.code == code)) is None:
            session.add(Role(code=code, name=name))
    await session.flush()
    for code, title, body in TEMPLATES:
        if await session.scalar(select(NotificationTemplate).where(NotificationTemplate.code == code)) is None:
            session.add(NotificationTemplate(code=code, title=title, body=body))
    for key, value in DEFAULTS.items():
        if await session.get(AppSetting, key) is None:
            session.add(AppSetting(key=key, value=value, updated_at=utcnow()))
    await ensure_customer_content(session)
    if await session.scalar(select(Category.id)) is None:
        for index, (title, slug, description) in enumerate(CATALOG):
            session.add(Category(title=title, slug=slug, description=description, sort_order=index))
    if await session.scalar(select(PackageTemplate.id)) is None:
        for title, description, credits, rub, stars, months, recommended, order in TARIFFS:
            session.add(
                PackageTemplate(
                    title=title,
                    description=description,
                    credits_count=credits,
                    price_rub_kopecks=rub,
                    price_xtr=stars,
                    duration_months=months,
                    is_recommended=recommended,
                    sort_order=order,
                )
            )
    await session.flush()
    await publish_case_translations(session)


async def seed_demo(session) -> None:
    settings = get_settings()
    if settings.is_production:
        raise RuntimeError("Демонстрационные данные нельзя загружать в production")
    await bootstrap(session)
    if await session.scalar(select(Material.id)) is not None:
        return

    by_slug = {row.slug: row for row in (await session.scalars(select(Category))).all()}
    for index, (title, slug, description) in enumerate(CATEGORIES):
        if slug in by_slug:
            continue
        row = Category(title=title, slug=slug, description=description, sort_order=index)
        session.add(row)
        by_slug[slug] = row
    await session.flush()
    for index, (title, slug, parent, description) in enumerate(CHILDREN):
        row = Category(
            title=title,
            slug=slug,
            description=description,
            parent_id=by_slug[parent].id,
            sort_order=index,
        )
        session.add(row)
        by_slug[slug] = row
    await session.flush()

    packages = [
        ("1 разбор", "Доступ на календарный месяц", 1, 69000, 50, 1, False, 1),
        ("3 разбора", "Доступ на календарный месяц", 3, 195000, 140, 1, False, 2),
        ("5 разборов", "Оптимальный учебный пакет на месяц", 5, 310000, 220, 1, True, 3),
        ("10 разборов", "Доступ на два календарных месяца", 10, 590000, 420, 2, False, 4),
        ("20 разборов", "Доступ на три календарных месяца", 20, 1120000, 780, 3, False, 5),
    ]
    template_rows = list(
        (await session.scalars(select(PackageTemplate).order_by(PackageTemplate.sort_order, PackageTemplate.created_at))).all()
    )
    for title, description, credits, rub, stars, months, recommended, order in packages:
        if template_rows:
            break
        row = PackageTemplate(
            title=title,
            description=description,
            credits_count=credits,
            price_rub_kopecks=rub,
            price_xtr=stars,
            duration_months=months,
            is_recommended=recommended,
            sort_order=order,
        )
        session.add(row)
        template_rows.append(row)
    await session.flush()

    storage = StorageService()
    tag_names = ["плотность", "пигмент", "рубец", "пересадка", "фотопротокол", "ожидания"]
    tags = {}
    for name in tag_names:
        tag = Tag(name=name, slug=slugify(name))
        session.add(tag)
        tags[name] = tag
    await session.flush()

    materials = []
    from io import BytesIO

    from PIL import Image, ImageDraw

    from app.models import MaterialTag

    for index, (title, category_slug, tag_name) in enumerate(TOPICS, start=1):
        cover = _image(Image, ImageDraw, BytesIO, index, (80, 38, 56))
        gallery_a = _image(Image, ImageDraw, BytesIO, index, (225, 236, 239))
        gallery_b = _image(Image, ImageDraw, BytesIO, index + 20, (247, 244, 239))
        cover_row = StoredFile(**storage.save(cover, "image/jpeg", f"cover-{index}.jpg", "authenticated"))
        file_a = StoredFile(**storage.save(gallery_a, "image/jpeg", f"a-{index}.jpg", "private"))
        file_b = StoredFile(**storage.save(gallery_b, "image/jpeg", f"b-{index}.jpg", "private"))
        session.add_all([cover_row, file_a, file_b])
        await session.flush()
        material = Material(
            category_id=by_slug[category_slug].id,
            cover_file_id=cover_row.id,
            slug=slugify(title),
            title=title,
            summary=_summary(title),
            content_outline=_outline(title),
            body_html=_body(title),
            status="published",
            is_featured=index <= 3,
            published_at=utcnow() - timedelta(days=20 - index),
        )
        session.add(material)
        await session.flush()
        session.add(MaterialMedia(material_id=material.id, file_id=cover_row.id, kind="cover", sort_order=0))
        session.add(MaterialMedia(material_id=material.id, file_id=file_a.id, kind="image", sort_order=1, caption="Учебная заглушка 1"))
        session.add(MaterialMedia(material_id=material.id, file_id=file_b.id, kind="image", sort_order=2, caption="Учебная заглушка 2"))
        if tag_name in tags:
            session.add(MaterialTag(material_id=material.id, tag_id=tags[tag_name].id))
        materials.append(material)

    demo = await upsert_telegram_user(
        session,
        {"id": 900000001, "first_name": "Ангелина", "last_name": "Демо", "username": "demo_master"},
    )
    empty = await upsert_telegram_user(
        session,
        {"id": 900000002, "first_name": "Мария", "last_name": "Без пакета", "username": "demo_guest"},
    )
    order, payment = await create_order(session, user=demo, template=template_rows[2], provider="mock", method=None, email=None)
    await confirm_mock(session, payment.id, demo)
    await open_material(session, demo, materials[0].id)

    expired_order, expired_payment = await create_order(
        session, user=empty, template=template_rows[0], provider="mock", method=None, email=None
    )
    await confirm_mock(session, expired_payment.id, empty)
    stale = await session.scalar(select(UserPackage).where(UserPackage.order_id == expired_order.id))
    stale.expires_at = utcnow() - timedelta(days=1)
    await expire_due_packages(session, empty.id)
    await session.flush()


def _image(image_cls, draw_cls, buffer_cls, number: int, color: tuple[int, int, int]) -> bytes:
    image = image_cls.new("RGB", (1200, 800), color)
    draw = draw_cls.Draw(image)
    draw.rectangle((80, 80, 1120, 720), outline=(255, 253, 249), width=4)
    draw.text((120, 360), f"DEMO {number:02d}", fill=(255, 253, 249))
    buffer = buffer_cls()
    image.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


async def run() -> None:
    async with SessionFactory() as session:
        await seed_demo(session)
        await session.commit()


if __name__ == "__main__":
    asyncio.run(run())
