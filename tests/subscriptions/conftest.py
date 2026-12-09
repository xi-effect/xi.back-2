from collections.abc import AsyncIterator
from uuid import UUID

import pytest
from faker import Faker
from pytest_lazy_fixtures import lf
from starlette.testclient import TestClient

from app.common.config import settings
from app.common.dependencies.authorization_dep import ProxyAuthData
from app.common.utils.datetime import datetime_utc_now
from app.subscriptions.models.auto_renewals_db import AutoRenewal
from app.subscriptions.models.payments_db import (
    AnyPayment,
    AutomaticSubscriptionPayment,
    ManualSubscriptionPayment,
    Payment,
)
from app.subscriptions.models.promocodes_db import Promocode
from app.subscriptions.models.subscriptions_db import Subscription
from app.subscriptions.services.plans_svc import FREE_PLAN, PRO_PLAN
from tests.common.active_session import ActiveSession
from tests.common.types import AnyJSON, PytestRequest
from tests.common.utils import repackage_json
from tests.factories import ProxyAuthDataFactory
from tests.subscriptions import factories


@pytest.fixture()
def outsider_auth_data() -> ProxyAuthData:
    return ProxyAuthDataFactory.build()


@pytest.fixture()
def outsider_client(
    client: TestClient, outsider_auth_data: ProxyAuthData
) -> TestClient:
    return TestClient(client.app, headers=outsider_auth_data.as_headers)


@pytest.fixture()
async def active_subscription(
    active_session: ActiveSession, authorized_user_id: int
) -> AsyncIterator[Subscription]:
    async with active_session():
        subscription = await Subscription.create(
            user_id=authorized_user_id,
            **factories.ActiveSubscriptionInputFactory.build_python(),
        )

    yield subscription

    async with active_session():
        await subscription.delete()


@pytest.fixture()
async def expired_subscription(
    active_session: ActiveSession, authorized_user_id: int
) -> AsyncIterator[Subscription]:
    async with active_session():
        subscription = await Subscription.create(
            user_id=authorized_user_id,
            **factories.ExpiredSubscriptionInputFactory.build_python(),
        )

    yield subscription

    async with active_session():
        await subscription.delete()


@pytest.fixture(
    params=[
        pytest.param(lf("active_subscription"), id="active_subscription"),
        pytest.param(lf("expired_subscription"), id="expired_subscription"),
    ],
)
def parametrized_subscription(request: PytestRequest[Subscription]) -> Subscription:
    return request.param


plan_parametrization = pytest.mark.parametrize(
    ("subscription", "expected_plan_data"),
    [
        pytest.param(None, FREE_PLAN, id="no_subscription"),
        pytest.param(
            lf("expired_subscription"),
            FREE_PLAN,
            id="expired_subscription",
        ),
        pytest.param(
            lf("active_subscription"),
            PRO_PLAN,
            id="active_subscription",
        ),
    ],
)

existing_subscription_parametrization = pytest.mark.parametrize(
    ("existing_subscription", "subscription_extended_from"),
    [
        pytest.param(None, None, id="no_subscription"),
        pytest.param(lf("expired_subscription"), None, id="expired_subscription"),
        pytest.param(
            lf("active_subscription"),
            lf("active_subscription.ends_at"),
            id="active_subscription",
        ),
    ],
)


@pytest.fixture()
async def auto_renewal(
    active_session: ActiveSession, authorized_user_id: int
) -> AsyncIterator[AutoRenewal]:
    async with active_session():
        auto_renewal = await AutoRenewal.create(
            user_id=authorized_user_id,
            **factories.AutoRenewalInputFactory.build_python(),
        )

    yield auto_renewal

    async with active_session():
        await AutoRenewal.delete_by_kwargs(user_id=authorized_user_id)


@pytest.fixture()
async def promocode(active_session: ActiveSession) -> Promocode:
    async with active_session():
        return await Promocode.create(
            **{
                **factories.PromocodeWithCodeInputFactory.build_python(),
                **factories.LimitedPeriodPromocodeSettingsFactory.build_python(),
            }
        )


@pytest.fixture()
async def promocode_data(promocode: Promocode) -> AnyJSON:
    return Promocode.ResponseSchema.model_validate(promocode).model_dump(mode="json")


@pytest.fixture()
async def other_promocode(active_session: ActiveSession) -> Promocode:
    async with active_session():
        return await Promocode.create(
            **{
                **factories.PromocodeWithCodeInputFactory.build_python(),
                **factories.LimitedPeriodPromocodeSettingsFactory.build_python(),
            }
        )


@pytest.fixture()
async def deleted_promocode(
    active_session: ActiveSession, promocode: Promocode
) -> Promocode:
    async with active_session():
        await promocode.delete()
    return promocode


@pytest.fixture()
async def redeemable_promocode(
    active_session: ActiveSession,
) -> AsyncIterator[Promocode]:
    async with active_session():
        promocode = await Promocode.create(
            **factories.PromocodeWithCodeInputFactory.build_python(
                max_account_age_days=None
            )
        )

    yield promocode

    async with active_session():
        await Promocode.delete_by_kwargs(id=promocode.id)


@pytest.fixture(scope="session")
def yookassa_credentials() -> str:
    return f"{settings.yookassa_shop_id}:{settings.yookassa_secret_key}"


@pytest.fixture()
async def pending_manual_subscription_payment(
    active_session: ActiveSession, authorized_user_id: int
) -> AsyncIterator[ManualSubscriptionPayment]:
    async with active_session():
        payment = await ManualSubscriptionPayment.create(
            user_id=authorized_user_id,
            **factories.StoredManualSubscriptionPaymentInputFactory.build_python(),
        )

    yield payment

    async with active_session():
        await Payment.delete_by_kwargs(id=payment.id)


@pytest.fixture()
async def completed_manual_subscription_payment(
    active_session: ActiveSession, authorized_user_id: int
) -> AsyncIterator[ManualSubscriptionPayment]:
    async with active_session():
        payment = await ManualSubscriptionPayment.create(
            user_id=authorized_user_id,
            completed_at=datetime_utc_now(),
            **factories.StoredManualSubscriptionPaymentInputFactory.build_python(),
        )

    yield payment

    async with active_session():
        await Payment.delete_by_kwargs(id=payment.id)


@pytest.fixture()
async def cancelled_manual_subscription_payment(
    faker: Faker, active_session: ActiveSession, authorized_user_id: int
) -> AsyncIterator[ManualSubscriptionPayment]:
    async with active_session():
        payment = await ManualSubscriptionPayment.create(
            user_id=authorized_user_id,
            completed_at=datetime_utc_now(),
            cancellation_reason=faker.sentence(),
            **factories.StoredManualSubscriptionPaymentInputFactory.build_python(),
        )

    yield payment

    async with active_session():
        await Payment.delete_by_kwargs(id=payment.id)


@pytest.fixture(
    params=[
        pytest.param(
            lf("pending_manual_subscription_payment"),
            id="pending_manual_subscription_payment",
        ),
        pytest.param(
            lf("completed_manual_subscription_payment"),
            id="completed_manual_subscription_payment",
        ),
        pytest.param(
            lf("cancelled_manual_subscription_payment"),
            id="cancelled_manual_subscription_payment",
        ),
    ],
)
def parametrized_manual_subscription_payment(
    request: PytestRequest[ManualSubscriptionPayment],
) -> ManualSubscriptionPayment:
    return request.param


@pytest.fixture()
async def pending_automatic_subscription_payment(
    active_session: ActiveSession, authorized_user_id: int
) -> AsyncIterator[AutomaticSubscriptionPayment]:
    async with active_session():
        payment = await AutomaticSubscriptionPayment.create(
            user_id=authorized_user_id,
            **factories.StoredAutomaticSubscriptionPaymentInputFactory.build_python(),
        )

    yield payment

    async with active_session():
        await Payment.delete_by_kwargs(id=payment.id)


@pytest.fixture()
async def completed_automatic_subscription_payment(
    active_session: ActiveSession, authorized_user_id: int
) -> AsyncIterator[AutomaticSubscriptionPayment]:
    async with active_session():
        payment = await AutomaticSubscriptionPayment.create(
            user_id=authorized_user_id,
            completed_at=datetime_utc_now(),
            **factories.StoredAutomaticSubscriptionPaymentInputFactory.build_python(),
        )

    yield payment

    async with active_session():
        await Payment.delete_by_kwargs(id=payment.id)


@pytest.fixture()
async def cancelled_automatic_subscription_payment(
    faker: Faker, active_session: ActiveSession, authorized_user_id: int
) -> AsyncIterator[AutomaticSubscriptionPayment]:
    async with active_session():
        payment = await AutomaticSubscriptionPayment.create(
            user_id=authorized_user_id,
            completed_at=datetime_utc_now(),
            cancellation_reason=faker.sentence(),
            **factories.StoredAutomaticSubscriptionPaymentInputFactory.build_python(),
        )

    yield payment

    async with active_session():
        await Payment.delete_by_kwargs(id=payment.id)


@pytest.fixture(
    params=[
        pytest.param(
            lf("pending_automatic_subscription_payment"),
            id="pending_automatic_subscription_payment",
        ),
        pytest.param(
            lf("completed_automatic_subscription_payment"),
            id="completed_automatic_subscription_payment",
        ),
        pytest.param(
            lf("cancelled_automatic_subscription_payment"),
            id="cancelled_automatic_subscription_payment",
        ),
    ],
)
def parametrized_automatic_subscription_payment(
    request: PytestRequest[AutomaticSubscriptionPayment],
) -> AutomaticSubscriptionPayment:
    return request.param


@pytest.fixture(
    params=[
        pytest.param(
            lf("pending_manual_subscription_payment"),
            id="manual_subscription_payment",
        ),
        pytest.param(
            lf("pending_automatic_subscription_payment"),
            id="automatic_subscription_payment",
        ),
    ],
)
def parametrized_pending_payment(request: PytestRequest[AnyPayment]) -> AnyPayment:
    return request.param


@pytest.fixture(
    params=[
        pytest.param(
            lf("completed_manual_subscription_payment"),
            id="manual_subscription_payment",
        ),
        pytest.param(
            lf("completed_automatic_subscription_payment"),
            id="automatic_subscription_payment",
        ),
    ],
)
def parametrized_completed_payment(request: PytestRequest[AnyPayment]) -> AnyPayment:
    return request.param


@pytest.fixture(
    params=[
        pytest.param(
            lf("parametrized_manual_subscription_payment"),
            id="manual_subscription_payment",
        ),
        pytest.param(
            lf("parametrized_automatic_subscription_payment"),
            id="automatic_subscription_payment",
        ),
    ],
)
def parametrized_payment(request: PytestRequest[AnyPayment]) -> AnyPayment:
    return request.param


@pytest.fixture()
def parametrized_payment_data(parametrized_payment: AnyPayment) -> AnyJSON:
    return repackage_json(parametrized_payment.ResponseSchema, parametrized_payment)


@pytest.fixture()
async def deleted_payment_id(
    active_session: ActiveSession,
    parametrized_pending_payment: AnyPayment,
) -> UUID:
    async with active_session():
        await parametrized_pending_payment.delete()
    return parametrized_pending_payment.id
