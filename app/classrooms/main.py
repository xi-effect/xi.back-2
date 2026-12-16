from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import fastapi
import faststream
from faststream.redis import RedisRouter
from sqlalchemy.ext.asyncio import create_async_engine

from app.classrooms.routes import (
    classrooms_int,
    classrooms_student_rst,
    classrooms_tutor_rst,
    enrollments_tutor_rst,
    invitations_student_rst,
    invitations_tutor_rst,
    tutorships_mub,
    tutorships_student_rst,
    tutorships_tutor_rst,
    user_plans_sub,
)
from app.common.config import settings
from app.common.dependencies.api_key_dep import APIKeyProtection
from app.common.dependencies.authorization_dep import ProxyAuthorized
from app.common.dependencies.mub_dep import MUBProtection
from app.common.fastapi_ext import APIRouterExt
from app.common.sqlalchemy_ext import db

engine = create_async_engine(
    url=settings.postgres_dsn,
    echo=settings.postgres_echo,
    pool_recycle=settings.postgres_pool_recycle,
)
bind_engine = db.engine_binder(engine)

outside_router = APIRouterExt(prefix="/api/public/classroom-service")

stream_router = RedisRouter(dependencies=[faststream.Depends(bind_engine)])
stream_router.include_router(user_plans_sub.router)

authorized_router = APIRouterExt(
    dependencies=[ProxyAuthorized],
    prefix="/api/protected/classroom-service",
)
authorized_router.include_router(invitations_tutor_rst.router)
authorized_router.include_router(invitations_student_rst.router)
authorized_router.include_router(tutorships_tutor_rst.router)
authorized_router.include_router(tutorships_student_rst.router)
authorized_router.include_router(classrooms_tutor_rst.router)
authorized_router.include_router(enrollments_tutor_rst.router)
authorized_router.include_router(classrooms_student_rst.router)

mub_router = APIRouterExt(
    dependencies=[MUBProtection],
    prefix="/mub/classroom-service",
)
mub_router.include_router(tutorships_mub.router)

internal_router = APIRouterExt(
    dependencies=[APIKeyProtection],
    prefix="/internal/classroom-service",
)
internal_router.include_router(classrooms_int.router)


@asynccontextmanager
async def lifespan(_: Any) -> AsyncIterator[None]:
    yield


api_router = APIRouterExt(
    lifespan=lifespan,
    dependencies=[fastapi.Depends(bind_engine)],
)
api_router.include_router(outside_router)
api_router.include_router(authorized_router)
api_router.include_router(mub_router)
api_router.include_router(internal_router)
