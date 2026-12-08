"""Notification templates, jobs, and delivery.

Purchase messages are transactional and are always queued.
Expiry, burn, and new-material messages respect the user's optional switches.
Each event has a dedupe key, so a retry cannot send it twice.
"""

import logging
import re
from html import escape

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import NotificationHistory, NotificationJob, NotificationTemplate, User
from app.services.timeutil import utcnow

logger = logging.getLogger(__name__)


class NoticeSkipped(Exception):
    """The message should not be retried."""

_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def render_template(body: str, values: dict) -> str:
    safe = {key: escape(str(val)) for key, val in values.items()}

    def replace(match: re.Match[str]) -> str:
        return safe.get(match.group(1), match.group(0))

    return _PLACEHOLDER.sub(replace, body)


async def enqueue(
    session: AsyncSession,
    *,
    template_code: str,
    user: User | None,
    values: dict,
    dedupe_key: str | None,
) -> NotificationJob | None:
    if user is not None and (user.bot_blocked or user.is_erased or user.is_blocked):
        return None
    try:
        async with session.begin_nested():
            job = NotificationJob(
                template_code=template_code,
                user_id=user.id if user else None,
                payload={"values": values},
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
        text = render_template(template.body, job.payload.get("values", {}))
        job.attempts += 1
        try:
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
