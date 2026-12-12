from enum import StrEnum, auto


# TODO rename YEARLY to ANNUALLY and SEMIYEARLY to SEMIANNUALLY
class SubscriptionPeriod(StrEnum):
    MONTHLY = auto()
    QUARTERLY = auto()
    SEMIYEARLY = auto()
    YEARLY = auto()


class DiscountedSubscriptionPeriod(StrEnum):
    QUARTERLY_DISCOUNTED = auto()
    SEMIYEARLY_DISCOUNTED = auto()
    YEARLY_DISCOUNTED = auto()
