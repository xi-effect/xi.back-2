import random
from collections.abc import AsyncIterator
from typing import cast

import pytest
from faker import Faker
from fastapi import HTTPException
from pydantic_marshals.contains import assert_contains
from respx import MockRouter

from app.common.config import settings
from app.common.schemas.content_sch import FileKind, YDocContentKind
from app.common.schemas.subscriptions_sch import PlanSchema
from app.content.models.files_db import File
from app.content.models.ydocs_db import YDoc
from app.content.services import storage_svc
from tests.common.active_session import ActiveSession
from tests.common.mock_stack import MockStack
from tests.common.respx_ext import assert_last_httpx_request
from tests.factories import PlanFactory

pytestmark = pytest.mark.anyio


@pytest.fixture()
async def storage_usage(
    faker: Faker,
    active_session: ActiveSession,
    tutor_user_id: int,
) -> AsyncIterator[int]:
    file_size: int = faker.pyint(min_value=1, max_value=10**6)
    ydoc_size: int = faker.pyint(min_value=1, max_value=10**6)

    async with active_session():
        await File.create(
            owner_id=tutor_user_id,
            uploader_id=tutor_user_id,
            name=faker.word(),
            extension=faker.file_extension(),
            kind=FileKind.UNCATEGORIZED,
            content_type=faker.mime_type(),
            size_bytes=file_size,
            file_tags=[],
        )
        await YDoc.create(
            owner_id=tutor_user_id,
            content_kind=YDocContentKind.NOTE,
            size_bytes=ydoc_size,
        )

    yield file_size + ydoc_size

    async with active_session():
        await File.delete_by_kwargs(owner_id=tutor_user_id)
        await YDoc.delete_by_kwargs(owner_id=tutor_user_id)


async def test_has_owner_reached_storage_limit_under_the_limit(
    faker: Faker,
    active_session: ActiveSession,
    tutor_user_id: int,
    storage_usage: int,
) -> None:
    async with active_session():
        assert not await storage_svc.has_owner_reached_storage_limit(
            owner_id=tutor_user_id,
            plan=PlanFactory.build(
                max_total_storage_bytes=storage_usage
                + faker.pyint(min_value=1, max_value=10**6)
            ),
        )


async def test_has_owner_reached_storage_limit_over_the_limit(
    active_session: ActiveSession,
    tutor_user_id: int,
    storage_usage: int,
) -> None:
    async with active_session():
        assert await storage_svc.has_owner_reached_storage_limit(
            owner_id=tutor_user_id,
            plan=PlanFactory.build(max_total_storage_bytes=storage_usage),
        )


storage_limit_parametrization = pytest.mark.parametrize(
    "is_storage_limit_reached",
    [
        pytest.param(False, id="under_the_limit"),
        pytest.param(True, id="over_the_limit"),
    ],
)


@storage_limit_parametrization
async def test_can_owner_edit_ydocs(
    mock_stack: MockStack,
    subscriptions_respx_mock: MockRouter,
    tutor_user_id: int,
    is_storage_limit_reached: bool,
) -> None:
    plan: PlanSchema = PlanFactory.build()
    subscriptions_bridge_mock = subscriptions_respx_mock.get(
        path=f"/users/{tutor_user_id}/plan/"
    ).respond(json=plan.model_dump(mode="json"))
    storage_limit_mock = mock_stack.enter_async_mock(
        storage_svc,
        "has_owner_reached_storage_limit",
        return_value=is_storage_limit_reached,
    )

    assert await storage_svc.can_owner_edit_ydocs(owner_id=tutor_user_id) is (
        not is_storage_limit_reached
    )

    storage_limit_mock.assert_awaited_once_with(owner_id=tutor_user_id, plan=plan)
    assert_last_httpx_request(
        subscriptions_bridge_mock,
        expected_headers={"X-Api-Key": settings.api_key},
    )


@storage_limit_parametrization
async def test_ensure_owner_is_under_storage_limit(
    mock_stack: MockStack,
    subscriptions_respx_mock: MockRouter,
    tutor_user_id: int,
    is_storage_limit_reached: bool,
) -> None:
    plan: PlanSchema = PlanFactory.build()
    subscriptions_bridge_mock = subscriptions_respx_mock.get(
        path=f"/users/{tutor_user_id}/plan/"
    ).respond(json=plan.model_dump(mode="json"))
    storage_limit_mock = mock_stack.enter_async_mock(
        storage_svc,
        "has_owner_reached_storage_limit",
        return_value=is_storage_limit_reached,
    )

    if is_storage_limit_reached:
        with pytest.raises(HTTPException) as exc_info:
            await storage_svc.ensure_owner_is_under_storage_limit(
                owner_id=tutor_user_id
            )
        assert_contains(
            exc_info,
            {"value": storage_svc.StorageLimitResponses.STORAGE_LIMIT_REACHED},
        )
    else:
        await storage_svc.ensure_owner_is_under_storage_limit(owner_id=tutor_user_id)

    storage_limit_mock.assert_awaited_once_with(owner_id=tutor_user_id, plan=plan)
    assert_last_httpx_request(
        subscriptions_bridge_mock,
        expected_headers={"X-Api-Key": settings.api_key},
    )


@storage_limit_parametrization
async def test_ensure_owner_can_upload_file(
    faker: Faker,
    mock_stack: MockStack,
    subscriptions_respx_mock: MockRouter,
    tutor_user_id: int,
    is_storage_limit_reached: bool,
) -> None:
    file_kind: FileKind = cast(FileKind, random.choice(list(FileKind)))
    upload_size: int = faker.pyint(min_value=1, max_value=10**6)
    plan: PlanSchema = PlanFactory.build(
        max_file_size_bytes_per_kind={
            file_kind: upload_size + faker.pyint(min_value=0, max_value=10**6)
        }
    )
    subscriptions_bridge_mock = subscriptions_respx_mock.get(
        path=f"/users/{tutor_user_id}/plan/"
    ).respond(json=plan.model_dump(mode="json"))
    storage_limit_mock = mock_stack.enter_async_mock(
        storage_svc,
        "has_owner_reached_storage_limit",
        return_value=is_storage_limit_reached,
    )

    if is_storage_limit_reached:
        with pytest.raises(HTTPException) as exc_info:
            await storage_svc.ensure_owner_can_upload_file(
                owner_id=tutor_user_id,
                file_kind=file_kind,
                upload_size=upload_size,
            )
        assert_contains(
            exc_info,
            {"value": storage_svc.StorageLimitResponses.STORAGE_LIMIT_REACHED},
        )
    else:
        await storage_svc.ensure_owner_can_upload_file(
            owner_id=tutor_user_id,
            file_kind=file_kind,
            upload_size=upload_size,
        )

    storage_limit_mock.assert_awaited_once_with(owner_id=tutor_user_id, plan=plan)
    assert_last_httpx_request(
        subscriptions_bridge_mock,
        expected_headers={"X-Api-Key": settings.api_key},
    )


async def test_ensure_owner_can_upload_file_over_size_limit(
    faker: Faker,
    subscriptions_respx_mock: MockRouter,
    tutor_user_id: int,
) -> None:
    file_kind: FileKind = cast(FileKind, random.choice(list(FileKind)))
    upload_size: int = faker.pyint(min_value=2, max_value=10**6)
    plan: PlanSchema = PlanFactory.build(
        max_file_size_bytes_per_kind={
            file_kind: upload_size - faker.pyint(min_value=1, max_value=upload_size)
        }
    )
    subscriptions_bridge_mock = subscriptions_respx_mock.get(
        path=f"/users/{tutor_user_id}/plan/"
    ).respond(json=plan.model_dump(mode="json"))

    with pytest.raises(HTTPException) as exc_info:
        await storage_svc.ensure_owner_can_upload_file(
            owner_id=tutor_user_id,
            file_kind=file_kind,
            upload_size=upload_size,
        )

    assert_contains(
        exc_info,
        {"value": storage_svc.FileSizeResponses.FILE_TOO_LARGE},
    )
    assert_last_httpx_request(
        subscriptions_bridge_mock,
        expected_headers={"X-Api-Key": settings.api_key},
    )
