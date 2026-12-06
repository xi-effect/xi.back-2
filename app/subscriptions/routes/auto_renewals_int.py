from typing import Self

from pydantic import AwareDatetime, BaseModel, model_validator

from app.common.fastapi_ext import APIRouterExt
from app.subscriptions.models.auto_renewals_db import AutoRenewal
from app.subscriptions.services import payments_svc

router = APIRouterExt(tags=["auto renewals"])


class AutoRenewalSearchRequestSchema(BaseModel):
    payment_created_from: AwareDatetime
    subscription_expiry_from: AwareDatetime

    @model_validator(mode="after")
    def validate_timestamp_order(self) -> Self:
        if self.subscription_expiry_from <= self.payment_created_from:
            raise ValueError(
                "subscription_expiry_from must be later in time than payment_created_from"
            )
        return self


@router.post(
    path="/subscription-auto-renewals/",
    summary="Charge all due subscription auto-renewals",
)
async def charge_auto_renewals(data: AutoRenewalSearchRequestSchema) -> None:
    auto_renewals = (
        await AutoRenewal.find_all_for_subscriptions_expiring_within_three_days(
            payment_created_from=data.payment_created_from,
            subscription_expiry_from=data.subscription_expiry_from,
        )
    )
    for auto_renewal in auto_renewals:
        await payments_svc.create_automatic_subscription_payment(auto_renewal)
