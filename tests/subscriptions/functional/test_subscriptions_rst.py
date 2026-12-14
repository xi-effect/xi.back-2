import pytest
from pytest_lazy_fixtures import lf
from starlette import status
from starlette.testclient import TestClient

from app.common.schemas.subscriptions_sch import PlanSchema
from app.subscriptions.models.auto_renewals_db import AutoRenewal
from app.subscriptions.models.payments_db import AutomaticSubscriptionPayment
from app.subscriptions.models.subscriptions_db import Subscription
from app.subscriptions.services.plans_svc import FREE_PLAN, PRO_PLAN
from tests.common.assert_contains_ext import assert_response
from tests.common.utils import repackage_json

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    "existing_auto_renewal",
    [
        pytest.param(None, id="no_auto_renewal"),
        pytest.param(lf("auto_renewal"), id="with_auto_renewal"),
    ],
)
async def test_current_subscription_retrieving(
    authorized_client: TestClient,
    parametrized_subscription: Subscription,
    existing_auto_renewal: AutoRenewal | None,
) -> None:
    assert_response(
        authorized_client.get(
            "/api/protected/subscription-service/users/current/subscription/",
        ),
        expected_json={
            "subscription": repackage_json(
                Subscription.ResponseSchema,
                parametrized_subscription,
            ),
            "auto_renewal": (
                None
                if existing_auto_renewal is None
                else repackage_json(AutoRenewal.ResponseSchema, existing_auto_renewal)
            ),
        },
    )


async def test_current_subscription_retrieving_subscription_not_found(
    authorized_client: TestClient,
) -> None:
    assert_response(
        authorized_client.get(
            "/api/protected/subscription-service/users/current/subscription/",
        ),
        expected_code=status.HTTP_404_NOT_FOUND,
        expected_json={"detail": "Subscription not found"},
    )


@pytest.mark.parametrize(
    ("existing_subscription", "expected_plan_data"),
    [
        pytest.param(None, FREE_PLAN, id="no_subscription"),
        pytest.param(lf("active_subscription"), PRO_PLAN, id="active_subscription"),
        pytest.param(lf("expired_subscription"), FREE_PLAN, id="expired_subscription"),
    ],
)
@pytest.mark.parametrize(
    "existing_auto_renewal",
    [
        pytest.param(None, id="no_auto_renewal"),
        pytest.param(lf("auto_renewal"), id="with_auto_renewal"),
    ],
)
@pytest.mark.parametrize(
    "existing_automatic_payment",
    [
        pytest.param(None, id="no_automatic_payment"),
        pytest.param(
            lf("cancelled_automatic_subscription_payment"),
            id="with_automatic_payment",
        ),
    ],
)
async def test_current_subscription_retrieving_v2(
    authorized_client: TestClient,
    existing_subscription: Subscription | None,
    expected_plan_data: PlanSchema,
    existing_auto_renewal: AutoRenewal | None,
    existing_automatic_payment: AutomaticSubscriptionPayment | None,
) -> None:
    assert_response(
        authorized_client.get(
            "/api/protected/subscription-service/users/current/v2/subscription/",
        ),
        expected_json={
            "plan": expected_plan_data.model_dump(mode="json"),
            "subscription": (
                None
                if existing_subscription is None
                else repackage_json(
                    Subscription.ResponseV2Schema,
                    existing_subscription,
                )
            ),
            "auto_renewal": (
                None
                if existing_auto_renewal is None
                else repackage_json(AutoRenewal.ResponseSchema, existing_auto_renewal)
            ),
            "latest_automatic_payment": (
                None
                if existing_automatic_payment is None
                else repackage_json(
                    AutomaticSubscriptionPayment.ResponseSchema,
                    existing_automatic_payment,
                )
            ),
        },
    )
