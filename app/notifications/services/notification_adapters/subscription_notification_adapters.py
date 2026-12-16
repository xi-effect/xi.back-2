from app.common.schemas.notifications_sch import (
    AutomaticPaymentCanceledV2NotificationPayloadSchema,
)
from app.notifications import texts
from app.notifications.services.notification_adapters.base_notification_adapter import (
    BaseNotificationAdapter,
)


class AutomaticPaymentCanceledV2NotificationAdapter(
    BaseNotificationAdapter[AutomaticPaymentCanceledV2NotificationPayloadSchema]
):
    def adapt_button_text(self) -> str:
        return texts.AUTOMATIC_PAYMENT_CANCELED_V2_BUTTON_TEXT

    def adapt_button_link(self) -> str:
        return self.build_url(
            path="/",
            params={
                "modal": "cancelled-automatic-payment",
                "payment_id": self.payload.payment_id,
            },
        )

    def adapt_message_text(self) -> str:
        match self.payload.cancellation_reason:
            case "insufficient_funds":
                return (
                    f"{texts.AUTOMATIC_PAYMENT_CANCELED_V2_MESSAGE_BASE}. "
                    f"{texts.AUTOMATIC_PAYMENT_CANCELED_V2_INSUFFICIENT_FUNDS_TEXT}"
                )
            case "payment_method_restricted":
                return (
                    f"{texts.AUTOMATIC_PAYMENT_CANCELED_V2_MESSAGE_BASE}. "
                    f"{texts.AUTOMATIC_PAYMENT_CANCELED_V2_PAYMENT_METHOD_RESTRICTED_TEXT}"
                )
            case _:
                return texts.AUTOMATIC_PAYMENT_CANCELED_V2_MESSAGE_BASE

    def adapt_email_theme(self) -> str:
        return texts.AUTOMATIC_PAYMENT_CANCELED_V2_EMAIL_THEME

    def adapt_email_pre_header(self) -> str:
        return texts.AUTOMATIC_PAYMENT_CANCELED_V2_EMAIL_PRE_HEADER

    def adapt_email_header(self) -> str:
        return texts.AUTOMATIC_PAYMENT_CANCELED_V2_EMAIL_HEADER

    def adapt_email_content(self) -> str:
        match self.payload.cancellation_reason:
            case "insufficient_funds":
                return (
                    f"{texts.AUTOMATIC_PAYMENT_CANCELED_V2_INSUFFICIENT_FUNDS_TEXT}. "
                    f"{texts.AUTOMATIC_PAYMENT_CANCELED_V2_EMAIL_CONTENT_BASE}"
                )
            case "payment_method_restricted":
                return (
                    f"{texts.AUTOMATIC_PAYMENT_CANCELED_V2_PAYMENT_METHOD_RESTRICTED_TEXT}. "
                    f"{texts.AUTOMATIC_PAYMENT_CANCELED_V2_EMAIL_CONTENT_BASE}"
                )
            case _:
                return texts.AUTOMATIC_PAYMENT_CANCELED_V2_EMAIL_CONTENT_BASE
