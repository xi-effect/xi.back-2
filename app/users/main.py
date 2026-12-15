from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import fastapi
from sqlalchemy.ext.asyncio import create_async_engine

from app.common.config import settings
from app.common.dependencies.api_key_dep import APIKeyProtection
from app.common.dependencies.authorization_dep import ProxyAuthorized
from app.common.dependencies.mub_dep import MUBProtection
from app.common.fastapi_ext import APIRouterExt
from app.common.sqlalchemy_ext import db
from app.users.routes import (
    avatar_rst,
    current_user_rst,
    email_change_rst,
    email_confirmation_rst,
    forms_rst,
    onboarding_rst,
    password_reset_rst,
    proxy_rst,
    reglog_rst,
    sessions_mub,
    sessions_rst,
    user_flag_kinds_mub,
    user_flags_rst,
    user_storage_items_rst,
    users_int,
    users_mub,
)

engine = create_async_engine(
    url=settings.postgres_dsn,
    echo=settings.postgres_echo,
    pool_recycle=settings.postgres_pool_recycle,
)
bind_engine = db.engine_binder(engine)

outside_router = APIRouterExt(prefix="/api/public/user-service")
outside_router.include_router(reglog_rst.router)
outside_router.include_router(forms_rst.router)
outside_router.include_router(email_confirmation_rst.public_router)
outside_router.include_router(email_change_rst.public_router)
outside_router.include_router(password_reset_rst.router)

authorized_router = APIRouterExt(
    dependencies=[ProxyAuthorized],
    prefix="/api/protected/user-service",
)
authorized_router.include_router(onboarding_rst.router)
authorized_router.include_router(current_user_rst.router)
authorized_router.include_router(email_confirmation_rst.protected_router)
authorized_router.include_router(email_change_rst.protected_router)
authorized_router.include_router(avatar_rst.router)
authorized_router.include_router(sessions_rst.router)
authorized_router.include_router(user_flags_rst.router)
authorized_router.include_router(user_storage_items_rst.router)

internal_router = APIRouterExt(
    dependencies=[APIKeyProtection],
    prefix="/internal/user-service",
)
internal_router.include_router(users_int.router)

mub_router = APIRouterExt(
    dependencies=[MUBProtection],
    prefix="/mub/user-service",
)
mub_router.include_router(users_mub.router)
mub_router.include_router(sessions_mub.router)
mub_router.include_router(user_flag_kinds_mub.router)


@asynccontextmanager
async def lifespan(_: Any) -> AsyncIterator[None]:
    settings.avatars_path.mkdir(exist_ok=True)
    yield


api_router = APIRouterExt(
    lifespan=lifespan,
    dependencies=[fastapi.Depends(bind_engine)],
)
api_router.include_router(outside_router)
api_router.include_router(authorized_router)
api_router.include_router(internal_router)
api_router.include_router(mub_router)
api_router.include_router(proxy_rst.router)
