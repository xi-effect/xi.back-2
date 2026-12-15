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
from app.invoices.routes import (
    invoice_item_templates_mub,
    invoice_item_templates_rst,
    invoices_mub,
    invoices_student_rst,
    invoices_tutor_rst,
)

engine = create_async_engine(
    url=settings.postgres_dsn,
    echo=settings.postgres_echo,
    pool_recycle=settings.postgres_pool_recycle,
)
bind_engine = db.engine_binder(engine)

outside_router = APIRouterExt(prefix="/api/public/invoice-service")

authorized_router = APIRouterExt(
    dependencies=[ProxyAuthorized],
    prefix="/api/protected/invoice-service",
)
authorized_router.include_router(invoice_item_templates_rst.router)
authorized_router.include_router(invoices_tutor_rst.router)
authorized_router.include_router(invoices_student_rst.router)

mub_router = APIRouterExt(
    dependencies=[MUBProtection],
    prefix="/mub/invoice-service",
)
mub_router.include_router(invoices_mub.router)
mub_router.include_router(invoice_item_templates_mub.router)

internal_router = APIRouterExt(
    dependencies=[APIKeyProtection],
    prefix="/internal/invoice-service",
)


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
