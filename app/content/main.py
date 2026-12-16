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
from app.common.utils.mimetypes import add_missing_mime_to_mimetypes
from app.content.routes import (
    classroom_files_rst,
    classroom_materials_student_rst,
    classroom_materials_tutor_rst,
    classroom_notes_tutor_rst,
    files_rst,
    library_files_rst,
    materials_tutor_rst,
    personal_materials_tutor_rst,
    storage_usage_tutor_rst,
    ydoc_files_rst,
    ydocs_int,
)

engine = create_async_engine(
    url=settings.postgres_dsn,
    echo=settings.postgres_echo,
    pool_recycle=settings.postgres_pool_recycle,
)
bind_engine = db.engine_binder(engine)

outside_router = APIRouterExt(prefix="/api/public/content-service")

authorized_router = APIRouterExt(
    dependencies=[ProxyAuthorized],
    prefix="/api/protected/content-service",
)
authorized_router.include_router(files_rst.router)
authorized_router.include_router(ydoc_files_rst.router)
authorized_router.include_router(library_files_rst.router)
authorized_router.include_router(classroom_files_rst.router)
authorized_router.include_router(materials_tutor_rst.router)
authorized_router.include_router(personal_materials_tutor_rst.router)
authorized_router.include_router(classroom_materials_tutor_rst.router)
authorized_router.include_router(classroom_materials_student_rst.router)
authorized_router.include_router(classroom_notes_tutor_rst.router)
authorized_router.include_router(storage_usage_tutor_rst.router)

internal_router = APIRouterExt(
    dependencies=[APIKeyProtection],
    prefix="/internal/content-service",
)
internal_router.include_router(ydocs_int.router)

mub_router = APIRouterExt(
    dependencies=[MUBProtection],
    prefix="/mub/content-service",
)


@asynccontextmanager
async def lifespan(_: Any) -> AsyncIterator[None]:
    (settings.storage_path / "files").mkdir(parents=True, exist_ok=True)
    (settings.storage_path / "ydocs").mkdir(parents=True, exist_ok=True)
    add_missing_mime_to_mimetypes()
    yield


api_router = APIRouterExt(
    lifespan=lifespan,
    dependencies=[fastapi.Depends(bind_engine)],
)
api_router.include_router(outside_router)
api_router.include_router(authorized_router)
api_router.include_router(internal_router)
api_router.include_router(mub_router)
