from sqlalchemy.ext.asyncio import create_async_engine

from app.common.config import Base as CommonBase, settings
from app.subscriptions.utils.yookassa_client import YooKassaClient


class Base(CommonBase):
    __abstract__ = True
    __engine__ = create_async_engine(
        url=settings.postgres_dsn,
        echo=settings.postgres_echo,
        pool_recycle=settings.postgres_pool_recycle,
    )


yookassa_client = YooKassaClient(
    base_url=settings.yookassa_server_base_url,
    shop_id=settings.yookassa_shop_id,
    secret_key=settings.yookassa_secret_key,
)
