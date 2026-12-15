from datetime import datetime
from typing import Self

from pydantic import AwareDatetime
from pydantic_marshals.sqlalchemy import MappedModel
from sqlalchemy import DateTime, case, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, mapped_column

from app.common.sqlalchemy_ext import db
from app.common.utils.datetime import datetime_utc_now
from app.notifications.config import Base


class RecipientNotificationReadCutoff(Base):
    __tablename__ = "recipient_notification_read_cutoffs"

    recipient_user_id: Mapped[int] = mapped_column(primary_key=True)
    cutoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime_utc_now
    )

    InputSchema = MappedModel.create(columns=[(cutoff_at, AwareDatetime)])
    ResponseSchema = InputSchema.extend(columns=[(updated_at, AwareDatetime)])

    @classmethod
    async def advance_by_recipient_user_id(
        cls,
        recipient_user_id: int,
        cutoff_at: datetime,
    ) -> Self:
        stmt = (
            insert(cls)
            .values(recipient_user_id=recipient_user_id, cutoff_at=cutoff_at)
            .on_conflict_do_update(
                index_elements=["recipient_user_id"],
                set_={
                    "cutoff_at": func.greatest(cls.cutoff_at, cutoff_at),
                    "updated_at": case(
                        (cls.cutoff_at < cutoff_at, datetime_utc_now()),
                        else_=cls.updated_at,
                    ),
                },
            )
            .returning(cls)
        )
        return (await db.session.execute(stmt)).scalar_one()
