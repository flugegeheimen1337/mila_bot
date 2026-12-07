import uuid

from fastapi import APIRouter, Cookie, Depends, Header
from fastapi.responses import FileResponse
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import AppError
from app.models import Material, MaterialMedia, StoredFile, UserLibrary
from app.services.auth_service import admin_from_token, user_from_token
from app.storage.service import StorageService

router = APIRouter(tags=["media"])


async def _viewer(
    authorization: str | None,
    db: AsyncSession,
    user_cookie: str | None = None,
    admin_cookie: str | None = None,
):
    user = None
    admin = None
    bearer_token = ""
    if authorization and authorization.lower().startswith("bearer "):
        bearer_token = authorization.split(" ", 1)[1].strip()
    if bearer_token:
        try:
            user = await user_from_token(db, bearer_token)
        except AppError:
            try:
                admin = await admin_from_token(db, bearer_token)
            except AppError:
                pass
    if user is None and user_cookie:
        try:
            user = await user_from_token(db, user_cookie)
        except AppError:
            pass
    if admin is None and admin_cookie:
        try:
            admin = await admin_from_token(db, admin_cookie)
        except AppError:
            pass
    return user, admin


async def _allowed(db: AsyncSession, user, admin, stored: StoredFile) -> bool:
    if admin is not None:
        return True
    if stored.visibility == "public":
        return True
    if user is None:
        return False
    if stored.visibility == "authenticated":
        return True
    owned = await db.scalar(
        select(UserLibrary.id)
        .join(Material, Material.id == UserLibrary.material_id)
        .where(
            UserLibrary.user_id == user.id,
            or_(
                Material.cover_file_id == stored.id,
                Material.id.in_(select(MaterialMedia.material_id).where(MaterialMedia.file_id == stored.id)),
            ),
        )
    )
    return owned is not None


@router.get("/media/{file_id}")
async def read_media(
    file_id: uuid.UUID,
    authorization: str | None = Header(default=None),
    baav_session: str | None = Cookie(default=None),
    baav_admin_session: str | None = Cookie(default=None),
    db: AsyncSession = Depends(get_db),
):
    return await _send(file_id, authorization, baav_session, baav_admin_session, db, thumb=False)


@router.get("/media/{file_id}/thumb")
async def read_thumb(
    file_id: uuid.UUID,
    authorization: str | None = Header(default=None),
    baav_session: str | None = Cookie(default=None),
    baav_admin_session: str | None = Cookie(default=None),
    db: AsyncSession = Depends(get_db),
):
    return await _send(file_id, authorization, baav_session, baav_admin_session, db, thumb=True)


async def _send(
    file_id: uuid.UUID,
    authorization: str | None,
    user_cookie: str | None,
    admin_cookie: str | None,
    db: AsyncSession,
    thumb: bool,
):
    stored = await db.get(StoredFile, file_id)
    if stored is None:
        raise AppError("not_found", "Файл не найден", 404)
    user, admin = await _viewer(authorization, db, user_cookie, admin_cookie)
    if not await _allowed(db, user, admin, stored):
        raise AppError("forbidden", "Нет доступа к файлу", 403)
    key = stored.thumb_key if thumb and stored.thumb_key else stored.storage_key
    path = StorageService().path_for(key)
    if not path.exists():
        raise AppError("not_found", "Файл не найден", 404)
    return FileResponse(path, media_type="image/jpeg" if thumb else stored.mime_type)
