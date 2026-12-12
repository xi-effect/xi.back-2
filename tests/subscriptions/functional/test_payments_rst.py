from base64 import b64encode
from uuid import UUID

import pytest
from freezegun import freeze_time
from pydantic_marshals.contains import assert_contains
from respx import MockRouter
from starlette import status
from starlette.testclient import TestClient

from app.common.config import settings
from app.common.schemas.users_sch import DetailedUserSchema
from app.common.utils.datetime import datetime_utc_now
from app.subscriptions.models.payments_db import (
    AnyPayment,
    ManualSubscriptionPayment,
    PaymentKind,
)
from app.subscriptions.schemas.subscriptions_sch import (
    DiscountedSubscriptionPeriod,
    SubscriptionPeriod,
)
from app.subscriptions.schemas.yookassa_sch import YooKassaPendingPaymentSchema
from app.subscriptions.services.payments_svc import RECEIPT_ITEM_DESCRIPTION_TEMPLATE
from tests.common.active_session import ActiveSession
from tests.common.assert_contains_ext import assert_response
from tests.common.respx_ext import assert_last_httpx_request
from tests.common.types import AnyJSON
from tests.factories import DetailedUserFactory
from tests.subscriptions import factories

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    ("period", "amount_roubles", "subscription_days", "expected_auto_renewal_period"),
    [
        pytest.param(
            SubscriptionPeriod.MONTHLY,
            1499,
            30,
            SubscriptionPeriod.MONTHLY,
            id=SubscriptionPeriod.MONTHLY.value,
        ),
        pytest.param(
            SubscriptionPeriod.QUARTERLY,
            3990,
            90,
            SubscriptionPeriod.QUARTERLY,
            id=SubscriptionPeriod.QUARTERLY.value,
        ),
        pytest.param(
            SubscriptionPeriod.SEMIYEARLY,
            7590,
            180,
            SubscriptionPeriod.SEMIYEARLY,
            id=SubscriptionPeriod.SEMIYEARLY.value,
        ),
        pytest.param(
            SubscriptionPeriod.YEARLY,
            13990,
            360,
            SubscriptionPeriod.YEARLY,
            id=SubscriptionPeriod.YEARLY.value,
        ),
        pytest.param(
            DiscountedSubscriptionPeriod.QUARTERLY_DISCOUNTED,
            2790,
            90,
            SubscriptionPeriod.QUARTERLY,
            id=DiscountedSubscriptionPeriod.QUARTERLY_DISCOUNTED.value,
        ),
        pytest.param(
            DiscountedSubscriptionPeriod.SEMIYEARLY_DISCOUNTED,
            5490,
            180,
            SubscriptionPeriod.SEMIYEARLY,
            id=DiscountedSubscriptionPeriod.SEMIYEARLY_DISCOUNTED.value,
        ),
        pytest.param(
            DiscountedSubscriptionPeriod.YEARLY_DISCOUNTED,
            10990,
            360,
            SubscriptionPeriod.YEARLY,
            id=DiscountedSubscriptionPeriod.YEARLY_DISCOUNTED.value,
        ),
    ],
)
@pytest.mark.parametrize(
    "should_auto_renew",
    [
        pytest.param(True, id="with_auto_renew"),
        pytest.param(False, id="no_auto_renew"),
    ],
)
@freeze_time()
async def test_manual_subscription_payment_creation(
    active_session: ActiveSession,
    authorized_client: TestClient,
    users_internal_respx_mock: MockRouter,
    yookassa_respx_mock: MockRouter,
    authorized_user_id: int,
    yookassa_credentials: str,
    period: SubscriptionPeriod | DiscountedSubscriptionPeriod,
    amount_roubles: int,
    subscription_days: int,
    expected_auto_renewal_period: SubscriptionPeriod,
    should_auto_renew: bool,
) -> None:
    user: DetailedUserSchema = DetailedUserFactory.build()
    users_internal_bridge_mock = users_internal_respx_mock.get(
        path=f"/users/{authorized_user_id}/"
    ).respond(json=user.model_dump(mode="json"))

    yookassa_payment: YooKassaPendingPaymentSchema = (
        factories.YooKassaPendingPaymentFactory.build()
    )
    yookassa_create_payment_mock = yookassa_respx_mock.post(path="/payments").respond(
        json=yookassa_payment.model_dump(mode="json")
    )

    payment_id: UUID = assert_response(
        authorized_client.post(
            "/api/protected/subscription-service/users/current/manual-subscription-payments/",
            json={"period": period, "should_auto_renew": should_auto_renew},
        ),
        expected_code=status.HTTP_201_CREATED,
        expected_json={
            "id": UUID,
            "kind": PaymentKind.MANUAL_SUBSCRIPTION,
            "provider_payment_id": yookassa_payment.id,
            "created_at": datetime_utc_now(),
            "amount_roubles": amount_roubles,
            "subscription_days": subscription_days,
            "confirmation_url": yookassa_payment.confirmation.confirmation_url,
            "completed_at": None,
            "cancellation_reason": None,
        },
    ).json()["id"]

    async with active_session():
        payment = await ManualSubscriptionPayment.find_first_by_id(payment_id)
        assert payment is not None
        assert_contains(
            payment,
            {"user_id": authorized_user_id, "kind": PaymentKind.MANUAL_SUBSCRIPTION},
        )
        await payment.delete()

    assert_last_httpx_request(
        users_internal_bridge_mock,
        expected_headers={"X-Api-Key": settings.api_key},
    )

    assert_last_httpx_request(
        yookassa_create_payment_mock,
        expected_headers={
            "Authorization": f"Basic {b64encode(yookassa_credentials.encode()).decode()}",
            "Idempotence-Key": str(payment_id),
        },
        expected_json={
            "amount": {"value": f"{amount_roubles:.2f}", "currency": "RUB"},
            "capture": True,
            "save_payment_method": should_auto_renew,
            "confirmation": {
                "type": "redirect",
                "return_url": f"{settings.yookassa_return_url}?payment_id={payment_id}",
            },
            "receipt": {
                "customer": {"email": user.email},
                "items": [
                    {
                        "description": RECEIPT_ITEM_DESCRIPTION_TEMPLATE.format(
                            subscription_days=subscription_days
                        ),
                        "amount": {"value": f"{amount_roubles:.2f}", "currency": "RUB"},
                        "vat_code": 1,
                        "quantity": 1,
                        "measure": "piece",
                        "payment_subject": "service",
                        "payment_mode": "full_payment",
                    }
                ],
            },
            "metadata": {
                "payment_id": str(payment_id),
                "auto_renewal_period": (
                    expected_auto_renewal_period if should_auto_renew else None
                ),
            },
        },
    )


async def test_payment_retrieving(
    authorized_client: TestClient,
    parametrized_payment: AnyPayment,
    parametrized_payment_data: AnyJSON,
) -> None:
    assert_response(
        authorized_client.get(
            "/api/protected/subscription-service/users/current"
            f"/payments/{parametrized_payment.id}/",
        ),
        expected_json=parametrized_payment_data,
    )


async def test_payment_retrieving_payment_access_denied(
    outsider_client: TestClient,
    parametrized_pending_payment: AnyPayment,
) -> None:
    assert_response(
        outsider_client.get(
            "/api/protected/subscription-service/users/current"
            f"/payments/{parametrized_pending_payment.id}/",
        ),
        expected_code=status.HTTP_403_FORBIDDEN,
        expected_json={"detail": "Payment access denied"},
    )


async def test_payment_retrieving_payment_not_found(
    authorized_client: TestClient,
    deleted_payment_id: UUID,
) -> None:
    assert_response(
        authorized_client.get(
            "/api/protected/subscription-service/users/current"
            f"/payments/{deleted_payment_id}/",
        ),
        expected_code=status.HTTP_404_NOT_FOUND,
        expected_json={"detail": "Payment not found"},
    )
