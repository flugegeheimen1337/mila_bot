"""Text for the empty-chat card Telegram titles “What can this bot do?”."""

import re

from app.services.notifications import render_template

DESCRIPTION = (
    "BAAV CASEBOOK — база знаний для мастеров SMP и трихологов.\n\n"
    "Здесь разборы, пакеты и библиотека уже открытых материалов.\n\n"
    "Откройте приложение кнопкой «База знаний» слева внизу."
)
SHORT_DESCRIPTION = "База знаний для мастеров SMP и трихологов"
_TAG = re.compile(r"<[^>]+>")


def greeting_card(body: str, app_name: str) -> str:
    """Plain text of the editable start template, short enough for Telegram's description."""

    rendered = render_template(
        body,
        {"name_part": "", "first_name": "", "app_name": app_name, "support": ""},
    )
    plain = _TAG.sub("", rendered)
    for escaped, char in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">")):
        plain = plain.replace(escaped, char)
    plain = re.sub(r"\n{3,}", "\n\n", plain).strip()
    return plain[:512]
