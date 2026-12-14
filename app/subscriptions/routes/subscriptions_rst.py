from typing import Annotated

from pydantic_marshals.base import CompositeMarshalModel

from app.common.dependencies.authorization_dep import AuthorizationData
from app.common.fastapi_ext import APIRouterExt
from app.common.schemas.subscriptions_sch import PlanSchema
from app.subscriptions.dependencies.subscriptions_dep import MySubscription
from app.subscriptions.models.auto_renewals_db import AutoRenewal
from app.subscriptions.models.payments_db import AutomaticSubscriptionPayment
from app.subscriptions.models.subscriptions_db import Subscription
from app.subscriptions.services import plans_svc

router = APIRouterExt(tags=["subscriptions"])


class DetailedSubscriptionSchema(CompositeMarshalModel):
    subscription: Annotated[Subscription, Subscription.ResponseSchema]
    auto_renewal: Annotated[AutoRenewal, AutoRenewal.ResponseSchema] | None


class DetailedSubscriptionV2Schema(CompositeMarshalModel):
    plan: PlanSchema
    subscription: Annotated[Subscription, Subscription.ResponseV2Schema] | None
    auto_renewal: Annotated[AutoRenewal, AutoRenewal.ResponseSchema] | None
    latest_automatic_payment: (
        Annotated[
            AutomaticSubscriptionPayment,
            AutomaticSubscriptionPayment.ResponseSchema,
        ]
        | None
    )


@router.get(
    "/users/current/subscription/",
    response_model=DetailedSubscriptionSchema.build_marshal(),
    summary="Use `GET /api/protected/subscription-service/users/current/v2/subscription/` instead",
    deprecated=True,
)
async def retrieve_current_subscription(
    subscription: MySubscription,
) -> DetailedSubscriptionSchema:
    return DetailedSubscriptionSchema(
        subscription=subscription,
        auto_renewal=await AutoRenewal.find_first_by_id(subscription.user_id),
    )


@router.get(
    path="/users/current/v2/subscription/",
    response_model=DetailedSubscriptionV2Schema.build_marshal(),
    summary="Retrieve subscription-related information for the current user",
)
async def retrieve_current_subscription_v2(
    auth_data: AuthorizationData,
) -> DetailedSubscriptionV2Schema:
    subscription = await Subscription.find_first_by_id(auth_data.user_id)
    return DetailedSubscriptionV2Schema(
        plan=plans_svc.build_plan_from_subscription(subscription=subscription),
        subscription=subscription,
        auto_renewal=await AutoRenewal.find_first_by_id(auth_data.user_id),
        latest_automatic_payment=await AutomaticSubscriptionPayment.find_first_by_kwargs(
            AutomaticSubscriptionPayment.created_at.desc(),
            AutomaticSubscriptionPayment.id.desc(),
            user_id=auth_data.user_id,
        ),
    )
