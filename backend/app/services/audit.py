import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Admin, AdminAuditLog


async def write_audit(
    session: AsyncSession,
    admin: Admin | None,
    action: str,
    entity_type: str,
    entity_id: str | None,
    reason: str = "",
    payload: dict | None = None,
) -> None:
    session.add(
        AdminAuditLog(
            admin_id=admin.id if admin else None,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            reason=reason,
            payload=payload or {},
        )
    )


def new_id() -> uuid.UUID:
    return uuid.uuid4()
