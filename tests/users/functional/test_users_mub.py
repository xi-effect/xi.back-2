from typing import Any

import pytest
from faker import Faker
from freezegun import freeze_time
from pytest_lazy_fixtures import lfc
from starlette import status
from starlette.testclient import TestClient

from app.common.utils.datetime import datetime_utc_now
from app.users.models.users_db import OnboardingStage, User
from tests.common.active_session import ActiveSession
from tests.common.assert_contains_ext import assert_nodata_response, assert_response
from tests.common.polyfactory_ext import BaseModelFactory
from tests.common.types import AnyJSON
from tests.users import factories

pytestmark = pytest.mark.anyio


@freeze_time()
async def test_user_creation_v2(
    mub_client: TestClient,
    active_session: ActiveSession,
    normalized_email: str,
    parametrized_email: str,
) -> None:
    user_input_data: AnyJSON = factories.UserInputV2Factory.build_json()

    user_id: int = assert_response(
        mub_client.post(
            "/mub/user-service/v2/users/",
            json={**user_input_data, "email": parametrized_email},
        ),
        expected_code=status.HTTP_201_CREATED,
        expected_json={
            **user_input_data,
            "email": normalized_email,
            "password": None,
            "id": int,
            "created_at": datetime_utc_now(),
            "default_layout": None,
            "theme": "system",
            "language": "ru",
            "onboarding_stage": OnboardingStage.EMAIL_CONFIRMATION,
            "password_last_changed_at": datetime_utc_now(),
            "email_confirmation_resend_allowed_at": datetime_utc_now(),
        },
    ).json()["id"]

    async with active_session():
        user = await User.find_first_by_id(user_id)
        assert user is not None
        assert user.is_password_valid(user_input_data["password"])
        await user.delete()


async def test_user_creation_v2_email_already_in_use(
    mub_client: TestClient,
    user: User,
) -> None:
    assert_response(
        mub_client.post(
            "/mub/user-service/v2/users/",
            json=factories.UserInputV2Factory.build_json(email=user.email),
        ),
        expected_code=status.HTTP_409_CONFLICT,
        expected_json={"detail": "Email already in use"},
    )


async def test_user_creation_v2_invalid_mub_key(
    client: TestClient,
    user: User,
    invalid_mub_key_headers: dict[str, Any] | None,
) -> None:
    assert_response(
        client.post(
            "/mub/user-service/v2/users/",
            json=factories.UserInputV2Factory.build_json(email=user.email),
            headers=invalid_mub_key_headers,
        ),
        expected_json={"detail": "Invalid key"},
        expected_code=status.HTTP_401_UNAUTHORIZED,
    )


async def test_user_getting(
    mub_client: TestClient,
    user: User,
    user_full_data: AnyJSON,
) -> None:
    assert_response(
        mub_client.get(f"/mub/user-service/users/{user.id}/"),
        expected_json=user_full_data,
    )


async def test_user_updating_new_email(
    mub_client: TestClient,
    normalized_email: str,
    parametrized_email: str,
    user: User,
    user_full_data: AnyJSON,
) -> None:
    new_user_data: AnyJSON = factories.UserFullPatchFactory.build_json()

    assert_response(
        mub_client.patch(
            f"/mub/user-service/users/{user.id}/",
            json={**new_user_data, "email": parametrized_email},
        ),
        expected_json={
            **user_full_data,
            **new_user_data,
            "email": normalized_email,
            "password": None,
        },
    )


async def test_user_updating_same_email(
    mub_client: TestClient,
    user: User,
    user_full_data: AnyJSON,
) -> None:
    new_user_data: AnyJSON = factories.UserFullPatchFactory.build_json()

    assert_response(
        mub_client.patch(
            f"/mub/user-service/users/{user.id}/",
            json={**new_user_data, "email": user.email},
        ),
        expected_json={
            **user_full_data,
            **new_user_data,
            "email": user.email,
            "password": None,
        },
    )


async def test_user_updating_email_already_in_use(
    mub_client: TestClient,
    user: User,
    other_user: User,
) -> None:
    assert_response(
        mub_client.patch(
            f"/mub/user-service/users/{user.id}/",
            json={"email": other_user.email},
        ),
        expected_code=status.HTTP_409_CONFLICT,
        expected_json={"detail": "Email already in use"},
    )


async def test_user_deleting(mub_client: TestClient, user: User) -> None:
    assert_nodata_response(mub_client.delete(f"/mub/user-service/users/{user.id}/"))


@pytest.mark.parametrize("method", ["GET", "PATCH", "DELETE"])
async def test_user_operations_invalid_mub_key(
    client: TestClient,
    user: User,
    invalid_mub_key_headers: dict[str, Any] | None,
    method: str,
) -> None:
    assert_response(
        client.request(
            method,
            f"/mub/user-service/users/{user.id}/",
            json={},
            headers=invalid_mub_key_headers,
        ),
        expected_json={"detail": "Invalid key"},
        expected_code=status.HTTP_401_UNAUTHORIZED,
    )


@pytest.mark.parametrize(
    ("method", "path", "body_factory"),
    [
        pytest.param("POST", "v2/users/", factories.UserInputV2Factory, id="create_v2"),
        pytest.param(
            "PATCH",
            lfc(lambda user: f"users/{user.id}/"),
            factories.UserFullPatchFactory,
            id="update",
        ),
    ],
)
async def test_user_operations_invalid_email(
    faker: Faker,
    mub_client: TestClient,
    method: str,
    path: str,
    body_factory: type[BaseModelFactory[Any]],
) -> None:
    assert_response(
        mub_client.request(
            method,
            f"/mub/user-service/{path}",
            json={**body_factory.build_json(), "email": faker.word()},
        ),
        expected_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        expected_json={
            "detail": [
                {
                    "type": "value_error",
                    "loc": ["body", "email"],
                }
            ],
        },
    )


@pytest.mark.parametrize("method", ["GET", "PATCH", "DELETE"])
async def test_user_not_found(
    mub_client: TestClient,
    deleted_user_id: int,
    method: str,
) -> None:
    assert_response(
        mub_client.request(
            method,
            f"/mub/user-service/users/{deleted_user_id}/",
            json={} if method == "PATCH" else None,
        ),
        expected_code=status.HTTP_404_NOT_FOUND,
        expected_json={"detail": "User not found"},
    )
