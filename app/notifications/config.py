from sqlalchemy.ext.asyncio import create_async_engine

from app.common.aiogram_ext import TelegramApp
from app.common.config import Base as CommonBase, settings
from app.notifications.utils.deep_links import DeepLinkProvider
from app.notifications.utils.vk_app import VKApp


class Base(CommonBase):
    __abstract__ = True
    __engine__ = create_async_engine(
        url=settings.postgres_dsn,
        echo=settings.postgres_echo,
        pool_recycle=settings.postgres_pool_recycle,
    )


telegram_app = TelegramApp()
vk_app = VKApp()

telegram_deep_link_provider = DeepLinkProvider(
    secret_keys=settings.telegram_connection_token_keys.keys,
    ttl=settings.telegram_connection_token_keys.encryption_ttl,
)
vk_connection_key_provider = DeepLinkProvider(
    secret_keys=settings.vk_connection_token_keys.keys,
    ttl=settings.vk_connection_token_keys.encryption_ttl,
)
