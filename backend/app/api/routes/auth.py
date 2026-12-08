from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, limit_auth, limit_login_poll
from app.api.present import user_package
from app.core.database import get_db
from app.core.security import verify_init_data, verify_login_widget
from app.models import UserLibrary
from app.services.auth_service import (
    consume_login_challenge,
    create_login_challenge,
    dev_user,
    issue_user_session,
    login_url,
    revoke_user_token,
    upsert_telegram_user,
)
from app.services.balance import expire_due_packages, list_active_packages, nearest_expiry, sum_balance
from app.services.timeutil import utcnow

router = APIRouter(prefix="/auth", tags=["auth"])
me = APIRouter(tags=["me"])


class InitDataIn(BaseModel):
    init_data: str = Field(min_length=1, max_length=4096)


class LoginWidgetIn(BaseModel):
    id: int
    first_name: str = ""
    last_name: str | None = None
    username: str | None = None
    photo_url: str | None = None
    auth_date: int
    hash: str


class DevLoginIn(BaseModel):
    password: str = ""


class BotCodeIn(BaseModel):
    code: str = Field(min_length=8, max_length=64)


def _agent(request: Request) -> str:
    return request.headers.get("user-agent", "")


@router.post("/telegram", dependencies=[Depends(limit_auth)])
async def telegram_webapp(body: InitDataIn, request: Request, db: AsyncSession = Depends(get_db)):
    profile = verify_init_data(body.init_data)
    user = await upsert_telegram_user(db, profile)
    token = await issue_user_session(db, user, _agent(request))
    return {"token": token, "user_id": str(user.id)}


@router.post("/telegram-login", dependencies=[Depends(limit_auth)])
async def telegram_login(body: LoginWidgetIn, request: Request, db: AsyncSession = Depends(get_db)):
    profile = verify_login_widget(body.model_dump())
    user = await upsert_telegram_user(db, profile)
    token = await issue_user_session(db, user, _agent(request))
    return {"token": token, "user_id": str(user.id)}


@router.post("/bot-link", dependencies=[Depends(limit_auth)])
async def bot_link(db: AsyncSession = Depends(get_db)):
    row = await create_login_challenge(db, "user")
    return {"code": row.code, "url": login_url("user", row.code)}


@router.post("/bot-link/poll", dependencies=[Depends(limit_login_poll)])
async def bot_link_poll(body: BotCodeIn, request: Request, db: AsyncSession = Depends(get_db)):
    return await consume_login_challenge(db, body.code, "user", _agent(request))


@router.post("/dev-login", dependencies=[Depends(limit_auth)])
async def development_login(body: DevLoginIn, request: Request, db: AsyncSession = Depends(get_db)):
    user = await dev_user(db)
    token = await issue_user_session(db, user, _agent(request))
    return {"token": token, "user_id": str(user.id)}


@router.post("/logout")
async def logout(authorization: str | None = Header(default=None), db: AsyncSession = Depends(get_db)):
    if authorization and authorization.lower().startswith("bearer "):
        await revoke_user_token(db, authorization.split(" ", 1)[1].strip())
    return {"ok": True}


class ProfilePatch(BaseModel):
    email: str | None = None
    notify_expiry: bool | None = None
    notify_new_materials: bool | None = None
    notify_burn: bool | None = None


@me.get("/me")
async def read_me(user=Depends(current_user), db: AsyncSession = Depends(get_db)):
    now = utcnow()
    await expire_due_packages(db, user.id, now)
    packages = await list_active_packages(db, user.id, now)
    library_count = await db.scalar(select(func.count()).select_from(UserLibrary).where(UserLibrary.user_id == user.id))
    expiry = await nearest_expiry(db, user.id, now)
    return {
        "id": str(user.id),
        "telegram_id": user.telegram_id,
        "username": user.username,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "photo_url": user.photo_url,
        "email": user.email,
        "balance": await sum_balance(db, user.id, now),
        "nearest_expiry": expiry.isoformat() if expiry else None,
        "notifications": {
            "expiry": user.notify_expiry,
            "new_materials": user.notify_new_materials,
            "burn": user.notify_burn,
        },
        "library_count": int(library_count or 0),
        "packages": [user_package(row) for row in packages],
    }


@me.patch("/me")
async def patch_me(body: ProfilePatch, user=Depends(current_user)):
    if body.email is not None:
        email = body.email.strip()
        if email and ("@" not in email or len(email) > 320):
            from app.core.errors import AppError

            raise AppError("email_invalid", "Укажите корректный email", 422)
        user.email = email or None
    if body.notify_expiry is not None:
        user.notify_expiry = body.notify_expiry
    if body.notify_new_materials is not None:
        user.notify_new_materials = body.notify_new_materials
    if body.notify_burn is not None:
        user.notify_burn = body.notify_burn
    user.updated_at = utcnow()
    return {"ok": True}
