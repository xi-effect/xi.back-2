from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import fastapi
import faststream
from faststream.redis import RedisRouter
from sqlalchemy.ext.asyncio import create_async_engine

from app.common.config import settings
from app.common.dependencies.api_key_dep import APIKeyProtection
from app.common.dependencies.authorization_dep import ProxyAuthorized
from app.common.dependencies.mub_dep import MUBProtection
from app.common.fastapi_ext import APIRouterExt
from app.common.sqlalchemy_ext import db
from app.datalake.routes import datalake_events_mub, datalake_events_sub

engine = create_async_engine(
    url=settings.postgres_dsn,
    echo=settings.postgres_echo,
    pool_recycle=settings.postgres_pool_recycle,
)
bind_engine = db.engine_binder(engine)

outside_router = APIRouterExt(prefix="/api/public/datalake-service")

stream_router = RedisRouter(dependencies=[faststream.Depends(bind_engine)])
stream_router.include_router(datalake_events_sub.router)

authorized_router = APIRouterExt(
    dependencies=[ProxyAuthorized],
    prefix="/api/protected/datalake-service",
)

internal_router = APIRouterExt(
    dependencies=[APIKeyProtection],
    prefix="/internal/datalake-service",
)

mub_router = APIRouterExt(prefix="/mub/datalake-service", dependencies=[MUBProtection])
mub_router.include_router(datalake_events_mub.router)


@asynccontextmanager
async def lifespan(_: Any) -> AsyncIterator[None]:
    yield


api_router = APIRouterExt(
    lifespan=lifespan,
    dependencies=[fastapi.Depends(bind_engine)],
)
api_router.include_router(outside_router)
api_router.include_router(authorized_router)
api_router.include_router(internal_router)
api_router.include_router(mub_router)
