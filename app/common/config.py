import sys
from pathlib import Path
from typing import ClassVar

import sentry_sdk
from cryptography.fernet import Fernet
from pydantic import BaseModel, Field, PostgresDsn, RedisDsn, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import (
    AsyncAttrs,
    AsyncEngine,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.common.fastapi_tmexio_ext import TMEXIOExt
from app.common.faststream_sentry_ext import FaststreamIntegration
from app.common.itsdangerous_ext import SignedTokenProvider
from app.common.livekit_ext import LiveKit
from app.common.schemas.content_sch import ContentTokenPayloadSchema
from app.common.sentry_ext import before_breadcrumb
from app.common.sqlalchemy_ext import (
    MappingBase,
    RoutingSession,
    sqlalchemy_naming_convention,
)


class SocketIOAdminSettings(BaseModel):
    username: str
    password: str

    is_production_mode: bool = True
    is_read_only: bool = False

    namespace_name: str = "/admin"
    server_stats_interval: int = 2


class FernetSettings(BaseModel):
    current_key: str = Field(default_factory=lambda: Fernet.generate_key().decode())
    backup_key: str | None = None
    encryption_ttl: int

    @computed_field
    @property
    def keys(self) -> list[str]:
        return (
            [self.current_key]
            if self.backup_key is None
            else [self.current_key, self.backup_key]
        )


class TelegramBotSettings(BaseModel):
    token: str
    webhook_token: str | None = None


class SupbotSettings(TelegramBotSettings):
    group_id: int


class VKBotSettings(BaseModel):
    api_token: str
    confirmation_code: str  # TODO receive automatically
    webhook_secret_key: str | None = None
    group_id: int


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        env_ignore_empty=True,
        nested_model_default_partial_update=True,
        extra="ignore",
    )

    instance_name: str = "local"

    production_mode: bool = False
    environment_name: str = "local"

    @computed_field
    @property
    def is_testing_mode(self) -> bool:
        return "pytest" in sys.modules

    api_key: str = "local"  # common for now, split later
    mub_key: str = "local"

    socketio_admin: SocketIOAdminSettings | None = None

    bridge_base_url: str = "http://localhost:5000"

    cookie_domain: str = "localhost"
    frontend_app_base_url: str = "https://app.sovlium.ru"
    frontend_vacancies_base_url: str = "https://vacancy.sovlium.ru/vacancy"

    password_reset_keys: FernetSettings = FernetSettings(encryption_ttl=60 * 60)
    email_confirmation_keys: FernetSettings = FernetSettings(
        encryption_ttl=60 * 60 * 24
    )
    telegram_connection_token_keys: FernetSettings = FernetSettings(
        encryption_ttl=60 * 5
    )
    vk_connection_token_keys: FernetSettings = FernetSettings(encryption_ttl=60 * 5)
    content_token_keys: FernetSettings = FernetSettings(
        encryption_ttl=60 * 60 * 24,
    )

    demo_webhook_url: str | None = None
    vacancy_webhook_url: str | None = None

    base_path: Path = Path.cwd()
    avatars_folder: Path = Path("avatars")

    @computed_field
    @property
    def avatars_path(self) -> Path:
        return self.base_path / self.avatars_folder

    storage_folder: Path = Path("storage")

    @computed_field
    @property
    def storage_path(self) -> Path:
        return self.base_path / self.storage_folder

    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_username: str = "test"
    postgres_password: str = "test"
    postgres_database: str = "test"

    @computed_field
    @property
    def postgres_dsn(self) -> str:
        return PostgresDsn.build(
            scheme="postgresql+psycopg",
            username=self.postgres_username,
            password=self.postgres_password,
            host=self.postgres_host,
            port=self.postgres_port,
            path=self.postgres_database,
        ).unicode_string()

    postgres_schema: str | None = None
    postgres_automigrate: bool = True
    postgres_echo: bool = True
    postgres_pool_recycle: int = 280

    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_faststream_db: int = 0
    redis_supbot_db: int = 1

    @computed_field
    @property
    def redis_faststream_dsn(self) -> str:
        return RedisDsn.build(
            scheme="redis",
            host=self.redis_host,
            port=self.redis_port,
            path=str(self.redis_faststream_db),
        ).unicode_string()

    @computed_field
    @property
    def redis_supbot_dsn(self) -> str:
        return RedisDsn.build(
            scheme="redis",
            host=self.redis_host,
            port=self.redis_port,
            path=str(self.redis_supbot_db),
        ).unicode_string()

    notifications_send_stream_name: str = "notifications.send"
    email_messages_send_stream_name: str = "email-messages.send"
    datalake_events_record_stream_name: str = "datalake-events.record"
    user_plans_updated_stream_name: str = "user-plans.updated"

    livekit_url: str = "ws://localhost:7880"
    livekit_api_key: str = "devkey"
    livekit_api_secret: str = "secret"
    livekit_demo_base_url: str = "https://meet.livekit.io/custom"

    unisender_go_api_key: str | None = None

    supbot: SupbotSettings | None = None
    telegram_notifications_bot: TelegramBotSettings | None = None
    telegram_server_base_url: str | None = None
    telegram_webhook_base_url: str | None = None

    vk_notifications_bot: VKBotSettings | None = None
    vk_server_base_url: str = "https://api.vk.ru/method"

    yookassa_server_base_url: str = "https://api.yookassa.ru/v3"
    yookassa_shop_id: str = "local"
    yookassa_secret_key: str = "local"
    yookassa_return_url: str = "https://app.sovlium.ru"

    sentry_dsn: str | None = None


settings = Settings()


if not settings.is_testing_mode and settings.sentry_dsn is not None:
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.environment_name,
        server_name=settings.instance_name,
        integrations=[
            FaststreamIntegration(),
            # other integrations are automatic
        ],
        before_breadcrumb=before_breadcrumb,
        traces_sample_rate=0,
        profiles_sample_rate=0,
        send_default_pii=True,
        max_request_body_size="always",
        send_client_reports=False,
        auto_session_tracking=False,
    )


engine = create_async_engine(
    url=settings.postgres_dsn,
    echo=settings.postgres_echo,
    pool_recycle=settings.postgres_pool_recycle,
)
db_meta = MetaData(
    naming_convention=sqlalchemy_naming_convention,
    schema=settings.postgres_schema,
)
sessionmaker = async_sessionmaker(
    bind=engine,
    expire_on_commit=False,
    sync_session_class=RoutingSession,
)


class Base(AsyncAttrs, DeclarativeBase, MappingBase):
    __tablename__: str | None
    __abstract__: bool
    __engine__: ClassVar[AsyncEngine]

    metadata = db_meta


livekit = LiveKit(
    url=settings.livekit_url,
    api_key=settings.livekit_api_key,
    api_secret=settings.livekit_api_secret,
)

content_token_provider = SignedTokenProvider[ContentTokenPayloadSchema](
    secret_keys=settings.content_token_keys.keys,
    encryption_ttl=settings.content_token_keys.encryption_ttl,
    payload_schema=ContentTokenPayloadSchema,
)

tmex = TMEXIOExt(
    async_mode="asgi",
    transports=["websocket"],
    cors_allowed_origins="*",
    logger=True,
    engineio_logger=True,
)
