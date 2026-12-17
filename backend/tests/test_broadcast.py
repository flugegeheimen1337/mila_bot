"""Broadcasts can carry a photo or an MP4, with the text as a caption when it fits."""

from io import BytesIO

from PIL import Image

from app.services.notifications import broadcast_requests, render_notice, telegram_html


def test_broadcast_keeps_bold_and_escapes_the_rest():
    assert telegram_html("Цена <b>690</b> <script>alert(1)</script>") == "Цена <b>690</b>"
    assert telegram_html('<b onclick="x">690</b>') == "<b>690</b>"
    assert telegram_html("{balance}") == "{balance}"
    assert telegram_html("<b><i>жирный курсив</i></b>") == "<b><i>жирный курсив</i></b>"


def test_broadcast_sends_bold_instead_of_showing_the_tag():
    assert render_notice("broadcast_manual", "{message}", {"message": "Цена <b>690</b>"}) == "Цена <b>690</b>"


def test_text_broadcast_is_one_message():
    calls = broadcast_requests(7, "Здравствуйте", [])
    assert calls == [("sendMessage", {"chat_id": 7, "text": "Здравствуйте", "parse_mode": "HTML"})]


def test_photo_uses_the_text_as_caption():
    calls = broadcast_requests(7, "Новый разбор", [{"url": "https://example.test/a.jpg", "kind": "photo"}])
    assert calls == [
        (
            "sendPhoto",
            {
                "chat_id": 7,
                "photo": "https://example.test/a.jpg",
                "caption": "Новый разбор",
                "parse_mode": "HTML",
            },
        )
    ]


def test_long_text_follows_the_video():
    text = "а" * 1025
    calls = broadcast_requests(7, text, [{"url": "https://example.test/a.mp4", "kind": "video"}])
    assert calls[0][0] == "sendVideo"
    assert "caption" not in calls[0][1]
    assert calls[1] == ("sendMessage", {"chat_id": 7, "text": text, "parse_mode": "HTML"})


def test_several_files_go_as_an_album():
    calls = broadcast_requests(
        7,
        "Подборка",
        [
            {"url": "https://example.test/a.jpg", "kind": "photo"},
            {"url": "https://example.test/b.mp4", "kind": "video"},
        ],
    )
    assert calls[0][0] == "sendMediaGroup"
    assert calls[0][1]["media"][0]["caption"] == "Подборка"
    assert calls[0][1]["media"][1]["type"] == "video"


def _jpeg() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (8, 8), (80, 38, 56)).save(buffer, format="JPEG")
    return buffer.getvalue()


async def test_broadcast_accepts_a_photo(client):
    from tests.test_platform import admin_headers

    headers = await admin_headers(client)
    uploaded = await client.post(
        "/api/admin/broadcasts/media",
        headers=headers,
        files={"file": ("card.jpg", _jpeg(), "image/jpeg")},
    )
    assert uploaded.status_code == 200, uploaded.text
    body = uploaded.json()
    assert body["kind"] == "photo"
    opened = await client.get(body["url"])
    assert opened.status_code == 200
    assert opened.headers["content-type"].startswith("image/")
    preview = await client.post(
        "/api/admin/broadcasts",
        headers=headers,
        json={"text": "Смотрите разбор", "media_ids": [body["id"]], "preview_only": True},
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["media"] == 1
    assert preview.json()["text"] == "Смотрите разбор"
