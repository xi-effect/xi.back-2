from unittest.mock import Mock

import pytest
from pytest_lazy_fixtures import lfc

from app.common.schemas import notifications_sch
from app.notifications import texts
from app.notifications.services.notification_adapters.subscription_notification_adapters import (
    AutomaticPaymentCanceledV2NotificationAdapter,
)
from tests.notifications import factories
from tests.notifications.utils import (
    assert_messenger_message_payload,
    assert_universal_email_message_payload,
)

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    ("cancellation_reason", "expected_message_text"),
    [
        pytest.param(
            "insufficient_funds",
            f"{texts.AUTOMATIC_PAYMENT_CANCELED_V2_MESSAGE_BASE}. "
            f"{texts.AUTOMATIC_PAYMENT_CANCELED_V2_INSUFFICIENT_FUNDS_TEXT}",
            id="insufficient_funds",
        ),
        pytest.param(
            "payment_method_restricted",
            f"{texts.AUTOMATIC_PAYMENT_CANCELED_V2_MESSAGE_BASE}. "
            f"{texts.AUTOMATIC_PAYMENT_CANCELED_V2_PAYMENT_METHOD_RESTRICTED_TEXT}",
            id="payment_method_restricted",
        ),
        pytest.param(
            lfc("faker.word"),
            texts.AUTOMATIC_PAYMENT_CANCELED_V2_MESSAGE_BASE,
            id="default_message",
        ),
    ],
)
async def test_automatic_payment_canceled_v2_messenger_adapting(
    notification_mock: Mock,
    cancellation_reason: str,
    expected_message_text: str,
) -> None:
    notification_payload = (
        factories.AutomaticPaymentCanceledV2NotificationPayloadFactory.build(
            kind=notifications_sch.NotificationKind.AUTOMATIC_PAYMENT_CANCELED_V2,
            cancellation_reason=cancellation_reason,
        )
    )

    notification_adapter = AutomaticPaymentCanceledV2NotificationAdapter(
        notification=notification_mock,
        payload=notification_payload,
    )

    assert_messenger_message_payload(
        notification_adapter.to_messenger_message_payload(),
        expected_notification_id=notification_mock.id,
        expected_message_text=expected_message_text,
        expected_button_text=texts.AUTOMATIC_PAYMENT_CANCELED_V2_BUTTON_TEXT,
        expected_button_link_path="/",
        expected_button_link_query={
            "modal": ["cancelled-automatic-payment"],
            "payment_id": [str(notification_payload.payment_id)],
        },
    )


@pytest.mark.parametrize(
    ("cancellation_reason", "expected_content"),
    [
        pytest.param(
            "insufficient_funds",
            f"{texts.AUTOMATIC_PAYMENT_CANCELED_V2_INSUFFICIENT_FUNDS_TEXT}. "
            f"{texts.AUTOMATIC_PAYMENT_CANCELED_V2_EMAIL_CONTENT_BASE}",
            id="insufficient_funds",
        ),
        pytest.param(
            "payment_method_restricted",
            f"{texts.AUTOMATIC_PAYMENT_CANCELED_V2_PAYMENT_METHOD_RESTRICTED_TEXT}. "
            f"{texts.AUTOMATIC_PAYMENT_CANCELED_V2_EMAIL_CONTENT_BASE}",
            id="payment_method_restricted",
        ),
        pytest.param(
            lfc("faker.word"),
            texts.AUTOMATIC_PAYMENT_CANCELED_V2_EMAIL_CONTENT_BASE,
            id="default_content",
        ),
    ],
)
async def test_automatic_payment_canceled_v2_email_adapting(
    notification_mock: Mock,
    cancellation_reason: str,
    expected_content: str,
) -> None:
    notification_payload = (
        factories.AutomaticPaymentCanceledV2NotificationPayloadFactory.build(
            kind=notifications_sch.NotificationKind.AUTOMATIC_PAYMENT_CANCELED_V2,
            cancellation_reason=cancellation_reason,
        )
    )

    notification_adapter = AutomaticPaymentCanceledV2NotificationAdapter(
        notification=notification_mock,
        payload=notification_payload,
    )

    assert_universal_email_message_payload(
        notification_adapter.to_universal_email_message_payload(),
        expected_notification_id=notification_mock.id,
        expected_theme=texts.AUTOMATIC_PAYMENT_CANCELED_V2_EMAIL_THEME,
        expected_pre_header=texts.AUTOMATIC_PAYMENT_CANCELED_V2_EMAIL_PRE_HEADER,
        expected_header=texts.AUTOMATIC_PAYMENT_CANCELED_V2_EMAIL_HEADER,
        expected_content=expected_content,
        expected_button_text=texts.AUTOMATIC_PAYMENT_CANCELED_V2_BUTTON_TEXT,
        expected_button_link_path="/",
        expected_button_link_query={
            "modal": ["cancelled-automatic-payment"],
            "payment_id": [str(notification_payload.payment_id)],
        },
    )
