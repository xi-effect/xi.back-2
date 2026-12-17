from datetime import timedelta
from typing import Final

import pytest
from freezegun import freeze_time

from app.users.models.sessions_db import Session
from tests.common.active_session import ActiveSession
from tests.common.mock_stack import MockStack

pytestmark = pytest.mark.anyio

days_to_renew: Final[int] = (Session.expiry_timeout - Session.renew_period_length).days


@pytest.mark.parametrize(
    ("active_for", "expected"),
    [
        pytest.param(days, days > days_to_renew)
        for days in range(Session.expiry_timeout.days)
        if days != days_to_renew
    ],
)
async def test_renewal_required_detection(
    session: Session,
    mock_stack: MockStack,
    active_for: int,
    expected: bool,
) -> None:
    with freeze_time(session.created_at + timedelta(days=active_for)):
        assert session.is_renewal_required() == expected


async def test_renewal_method(
    mock_stack: MockStack,
    active_session: ActiveSession,
    session: Session,
) -> None:
    old_token = session.token
    old_expiry = session.expires_at
    async with active_session():
        session.renew()
    assert session.token != old_token
    assert session.expires_at > old_expiry
