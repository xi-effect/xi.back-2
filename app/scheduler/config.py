from datetime import timedelta
from typing import Final

from sqlalchemy.ext.asyncio import create_async_engine

from app.common.config import Base as CommonBase, settings


class Base(CommonBase):
    __abstract__ = True
    __engine__ = create_async_engine(
        url=settings.postgres_dsn,
        echo=settings.postgres_echo,
        pool_recycle=settings.postgres_pool_recycle,
    )


MIN_EVENT_INSTANCE_DURATION: Final[timedelta] = timedelta()
MAX_EVENT_INSTANCE_DURATION: Final[timedelta] = timedelta(hours=12)
MAX_TIMEDELTA_TO_THE_PAST: Final[timedelta] = timedelta(days=-370)
MAX_TIMEDELTA_TO_THE_FUTURE: Final[timedelta] = timedelta(days=370)
