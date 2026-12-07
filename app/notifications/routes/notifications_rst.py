from collections.abc import Iterator
from typing import Annotated

from fastapi import Query
from pydantic import AwareDatetime, BaseModel
from starlette import status

from app.common.dependencies.authorization_dep import AuthorizationData
from app.common.fastapi_ext import APIRouterExt
from app.notifications.dependencies.recipient_notifications_dep import (
    MyRecipientNotificationByID,
)
from app.notifications.models.notifications_db import (
    Notification,
    NotificationSearchRequestSchema,
)
from app.notifications.models.recipient_notification_read_cutoffs_db import (
    RecipientNotificationReadCutoff,
)
from app.notifications.models.recipient_notifications_db import RecipientNotification

router = APIRouterExt(tags=["notifications"])


class RecipientNotificationResponseSchema(BaseModel):
    notification: Notification.ResponseSchema
    read_at: AwareDatetime | None


def convert_recipient_notification(
    recipient_notification: RecipientNotification,
    recipient_notification_read_cutoff: RecipientNotificationReadCutoff | None,
) -> RecipientNotificationResponseSchema:
    cutoff_read_at: AwareDatetime | None = (
        recipient_notification_read_cutoff.updated_at
        if recipient_notification_read_cutoff is not None
        and recipient_notification.notification.created_at
        <= recipient_notification_read_cutoff.cutoff_at
        else None
    )
    return RecipientNotificationResponseSchema(
        notification=recipient_notification.notification,
        read_at=recipient_notification.read_at or cutoff_read_at,
    )


@router.post(
    path="/users/current/notifications/searches/",
    response_model=list[RecipientNotificationResponseSchema],
    summary="List paginated notifications for the current user",
)
async def list_notifications(
    auth_data: AuthorizationData,
    data: NotificationSearchRequestSchema,
) -> Iterator[RecipientNotificationResponseSchema]:
    recipient_notification_read_cutoff = (
        await RecipientNotificationReadCutoff.find_first_by_id(auth_data.user_id)
    )
    recipient_notifications = (
        await RecipientNotification.find_paginated_by_recipient_user_id(
            recipient_user_id=auth_data.user_id,
            search_params=data,
        )
    )
    return (
        convert_recipient_notification(
            recipient_notification=recipient_notification,
            recipient_notification_read_cutoff=recipient_notification_read_cutoff,
        )
        for recipient_notification in recipient_notifications
    )


@router.get(
    path="/users/current/unread-notifications-count/",
    summary="Count unread notifications for the current user",
)
async def count_unread_notifications(
    auth_data: AuthorizationData,
    limit: Annotated[int, Query(gt=0, le=100)] = 100,
) -> int:
    return await RecipientNotification.count_unread_by_recipient_user_id(
        recipient_user_id=auth_data.user_id,
        limit=limit,
    )


@router.put(
    path="/users/current/notification-read-cutoff/",
    response_model=RecipientNotificationReadCutoff.ResponseSchema,
    summary="Advance the recipient notification read cutoff for the current user",
)
async def advance_recipient_notification_read_cutoff(
    auth_data: AuthorizationData,
    data: RecipientNotificationReadCutoff.InputSchema,
) -> RecipientNotificationReadCutoff:
    return await RecipientNotificationReadCutoff.advance_by_recipient_user_id(
        recipient_user_id=auth_data.user_id,
        cutoff_at=data.cutoff_at,
    )


@router.post(
    path="/users/current/notifications/{notification_id}/read/",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Mark a notification by id as read by the current user",
)
async def mark_notification_as_read(
    recipient_notification: MyRecipientNotificationByID,
) -> None:
    if recipient_notification.read_at is not None:
        return
    recipient_notification.mark_as_read()
