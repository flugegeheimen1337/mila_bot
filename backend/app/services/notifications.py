"""Notification templates, jobs, and delivery.

Purchase messages are transactional and are always queued.
Expiry, burn, and new-material messages respect the user's optional switches.
Each event has a dedupe key, so a retry cannot send it twice.
"""

import logging
import re
from html import escape
from html.parser import HTMLParser

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import NotificationHistory, NotificationJob, NotificationTemplate, User
from app.services.timeutil import utcnow

logger = logging.getLogger(__name__)


class NoticeSkipped(Exception):
    """The message should not be retried."""

_PLACEHOLDER = re.compile(r"\{(\w+)\}")
CAPTION_LIMIT = 1024


class _TelegramHTML(HTMLParser):
    """Keep Telegram inline formatting and escape everything else."""

    _TAGS = {"b": "b", "strong": "b", "i": "i", "em": "i", "u": "u", "ins": "u", "s": "s", "strike": "s", "del": "s"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.stack: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in {"script", "style"}:
            self.skip += 1
            return
        if self.skip:
            return
        if tag == "br":
            self.parts.append("\n")
            return
        if tag in {"p", "div"} and self.parts and not self.parts[-1].endswith("\n"):
            self.parts.append("\n")
        mapped = self._TAGS.get(tag)
        if mapped:
            self.stack.append(mapped)
            self.parts.append(f"<{mapped}>")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"script", "style"} and self.skip:
            self.skip -= 1
            return
        if self.skip:
            return
        if tag in {"p", "div"} and (not self.parts or not self.parts[-1].endswith("\n")):
            self.parts.append("\n")
        mapped = self._TAGS.get(tag)
        if mapped and mapped in self.stack:
            while self.stack:
                current = self.stack.pop()
                self.parts.append(f"</{current}>")
                if current == mapped:
                    break

    def handle_data(self, data: str) -> None:
        if self.skip or not data:
            return
        self.parts.append(escape(data))

    def result(self) -> str:
        while self.stack:
            self.parts.append(f"</{self.stack.pop()}>")
        return "".join(self.parts).strip()


def telegram_html(text: str) -> str:
    parser = _TelegramHTML()
    parser.feed(text or "")
    parser.close()
    return parser.result()


def render_template(body: str, values: dict, *, raw_keys: frozenset[str] = frozenset()) -> str:
    safe = {key: str(val) if key in raw_keys else escape(str(val)) for key, val in values.items()}

    def replace(match: re.Match[str]) -> str:
        return safe.get(match.group(1), match.group(0))

    return _PLACEHOLDER.sub(replace, body)


def render_notice(template_code: str, body: str, values: dict) -> str:
    prepared = dict(values)
    raw: set[str] = set()
    if template_code == "broadcast_manual" and "message" in prepared:
        prepared["message"] = telegram_html(str(prepared["message"]))
        raw.add("message")
    return render_template(body, prepared, raw_keys=frozenset(raw))


def broadcast_requests(chat_id: int, text: str, media: list[dict]) -> list[tuple[str, dict]]:
    """Telegram calls for one recipient. A caption can hold 1024 characters; a longer text follows the file."""

    text = text.strip()
    items = [item for item in media if item.get("url") and item.get("kind") in {"photo", "video"}][:10]
    if not items:
        if not text:
            return []
        return [("sendMessage", {"chat_id": chat_id, "text": text, "parse_mode": "HTML"})]
    caption = text if text and len(text) <= CAPTION_LIMIT else ""
    followup = text if text and not caption else ""
    if len(items) == 1:
        item = items[0]
        method = "sendPhoto" if item["kind"] == "photo" else "sendVideo"
        field = "photo" if item["kind"] == "photo" else "video"
        body: dict = {"chat_id": chat_id, field: item["url"]}
        if caption:
            body["caption"] = caption
            body["parse_mode"] = "HTML"
        calls = [(method, body)]
    else:
        group = []
        for index, item in enumerate(items):
            entry = {"type": item["kind"], "media": item["url"]}
            if index == 0 and caption:
                entry["caption"] = caption
                entry["parse_mode"] = "HTML"
            group.append(entry)
        calls = [("sendMediaGroup", {"chat_id": chat_id, "media": group})]
    if followup:
        calls.append(("sendMessage", {"chat_id": chat_id, "text": followup, "parse_mode": "HTML"}))
    return calls


async def enqueue(
    session: AsyncSession,
    *,
    template_code: str,
    user: User | None,
    values: dict,
    dedupe_key: str | None,
    media: list[dict] | None = None,
) -> NotificationJob | None:
    if user is not None and (user.bot_blocked or user.is_erased or user.is_blocked):
        return None
    try:
        async with session.begin_nested():
            job = NotificationJob(
                template_code=template_code,
                user_id=user.id if user else None,
                payload={"values": values, "media": media or []},
                status="pending",
                scheduled_at=utcnow(),
                dedupe_key=dedupe_key,
            )
            session.add(job)
            await session.flush()
    except IntegrityError:
        logger.info("notification_duplicate", extra={"dedupe_key": dedupe_key})
        return None
    return job


async def deliver_pending(session: AsyncSession, sender, limit: int = 30) -> int:
    """Send a batch. `sender` is an object with async send_message(telegram_id, text)."""

    jobs = (
        await session.scalars(
            select(NotificationJob)
            .where(NotificationJob.status == "pending", NotificationJob.scheduled_at <= utcnow())
            .order_by(NotificationJob.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    ).all()
    sent = 0
    for job in jobs:
        template = await session.scalar(
            select(NotificationTemplate).where(NotificationTemplate.code == job.template_code)
        )
        user = await session.get(User, job.user_id) if job.user_id else None
        if template is None or not template.is_active or user is None:
            job.status = "skipped"
            job.last_error = "template_or_user_missing"
            continue
        payload = job.payload or {}
        text = render_notice(template.code, template.body, payload.get("values", {}))
        media = payload.get("media") or []
        job.attempts += 1
        try:
            if media:
                await sender.send_broadcast(user.telegram_id, text, media)
            else:
                await sender.send_message(user.telegram_id, text)
        except NoticeSkipped as exc:
            job.status = "skipped"
            job.last_error = str(exc)[:500]
            session.add(NotificationHistory(job_id=job.id, user_id=user.id, status="skipped", error=job.last_error))
            continue
        except Exception as exc:
            message = str(exc)
            forbidden = "forbidden" in message.lower() or "blocked" in message.lower()
            if forbidden:
                user.bot_blocked = True
                job.status = "skipped"
                job.last_error = "bot_blocked"
            elif job.attempts >= 3:
                job.status = "failed"
                job.last_error = message[:500]
            else:
                job.last_error = message[:500]
            session.add(
                NotificationHistory(job_id=job.id, user_id=user.id, status=job.status, error=job.last_error)
            )
            logger.warning("notification_send_failed", extra={"template": job.template_code})
            continue
        job.status = "sent"
        job.sent_at = utcnow()
        session.add(NotificationHistory(job_id=job.id, user_id=user.id, status="sent"))
        sent += 1
    return sent
