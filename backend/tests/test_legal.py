from app.content.legal_documents import LEGAL, is_placeholder, needs_legal_refresh
from app.services.sanitize import sanitize_html


def test_customer_legal_texts_keep_wording_and_links():
    offer = LEGAL["legal_offer"]["html"]
    privacy = LEGAL["legal_privacy"]["html"]
    consent = LEGAL["legal_terms"]["html"]
    assert "690 рублей" in offer
    assert "30 календарных дней" in offer
    assert "mailto:baavsmp@gmail.com" in offer
    assert "https://topsmp.ru/" in offer
    assert "https://topsmp.ru/." not in offer
    assert "152-ФЗ" in privacy
    assert "CVV/CVC" in privacy
    assert 'href="https://yookassa.ru/"' in privacy
    assert "yookassa.ru/)" not in privacy
    assert "Добровольная обратная связь" in consent
    assert "сервер в Германии" in privacy
    assert "не осуществляет трансграничную передачу" not in privacy
    assert "сервер в Германии" in consent
    assert is_placeholder("<p>Текст оферты будет добавлен администратором.</p>")
    assert needs_legal_refresh("<p>Текст оферты будет добавлен администратором.</p>")
    assert needs_legal_refresh("<p>1.1. Уже опубликованный текст без строки редакции.</p>")
    assert not needs_legal_refresh(offer)
    for document in (offer, privacy, consent):
        cleaned = sanitize_html(document)
        assert "Редакция 1.0" in cleaned
        assert "<script" not in cleaned
        assert "baavsmp@gmail.com" in cleaned


async def test_legal_pages_publish_the_customer_texts(client):
    offer = await client.get("/api/legal/offer")
    privacy = await client.get("/api/legal/privacy")
    consent = await client.get("/api/legal/terms")
    assert offer.status_code == 200
    assert offer.json()["title"] == "Публичная оферта"
    assert "11 200 рублей" in offer.json()["html"]
    assert privacy.json()["title"] == "Политика конфиденциальности"
    assert "152-ФЗ" in privacy.json()["html"]
    assert consent.json()["title"] == "Согласие на обработку персональных данных"
    assert "90 календарных дней" in consent.json()["html"]
    settings = await client.get("/api/settings/public")
    assert settings.json()["support_contact"] == "baavsmp@gmail.com, +7 977 747-69-55"
