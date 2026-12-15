from sqlalchemy.ext.asyncio import create_async_engine

from app.common.aiogram_ext import TelegramApp
from app.common.config import Base as CommonBase, settings


class Base(CommonBase):
    __abstract__ = True
    __engine__ = create_async_engine(
        url=settings.postgres_dsn,
        echo=settings.postgres_echo,
        pool_recycle=settings.postgres_pool_recycle,
    )


telegram_app = TelegramApp()
