from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from freezegun import freeze_time
from pydantic_marshals.contains import assert_contains
from pytest_lazy_fixtures import lfc
from starlette import status
from starlette.testclient import TestClient

from app.common.config import content_token_provider
from app.common.schemas.content_sch import (
    ContentTokenPayloadSchema,
    YDocAccessLevel,
    YDocContentKind,
)
from app.common.utils.datetime import datetime_utc_now
from app.content.models.materials_db import ClassroomNoteMaterial
from app.content.services import storage_svc
from tests.common.active_session import ActiveSession
from tests.common.assert_contains_ext import assert_response
from tests.common.mock_stack import MockStack
from tests.common.types import AnyJSON

pytestmark = pytest.mark.anyio


@freeze_time()
async def test_classroom_note_creation(
    active_session: ActiveSession,
    mock_stack: MockStack,
    tutor_user_id: int,
    tutor_client: TestClient,
    classroom_id: int,
) -> None:
    storage_limit_mock = mock_stack.enter_async_mock(
        storage_svc, "ensure_owner_is_under_storage_limit", return_value=None
    )  # limiting is tested in test_storage_svc.py

    response_json: AnyJSON = assert_response(
        tutor_client.post(
            "/api/protected/content-service/roles/tutor"
            f"/classrooms/{classroom_id}/note/storage-item/"
        ),
        expected_code=status.HTTP_201_CREATED,
        expected_json={"ydoc_id": UUID, "content_token": str},
    ).json()

    async with active_session():
        classroom_note_material = await ClassroomNoteMaterial.find_first_by_kwargs(
            classroom_id=classroom_id,
        )
        assert classroom_note_material is not None
        assert_contains(classroom_note_material, {"updated_at": datetime_utc_now()})

        assert_contains(
            classroom_note_material.main_ydoc,
            {
                "owner_id": tutor_user_id,
                "content_kind": YDocContentKind.NOTE,
                "size_bytes": 0,
                "created_at": datetime_utc_now(),
                "updated_at": datetime_utc_now(),
            },
        )
        assert not classroom_note_material.main_ydoc.path.exists()

        expected_content_token_payload = ContentTokenPayloadSchema(
            material_id=classroom_note_material.id,
            ydoc_id=classroom_note_material.main_ydoc_id,
            user_id=tutor_user_id,
            can_upload_files=True,
            can_read_files=True,
            can_add_library_files=True,
            ydoc_access_level=YDocAccessLevel.READ_WRITE,
        )
        assert_contains(
            response_json,
            {
                "ydoc_id": classroom_note_material.main_ydoc_id,
                "content_token": content_token_provider.serialize_and_sign(
                    expected_content_token_payload
                ),
            },
        )

        await classroom_note_material.delete()
        await classroom_note_material.main_ydoc.delete()

    storage_limit_mock.assert_awaited_once_with(owner_id=tutor_user_id)


async def test_classroom_note_creation_classroom_note_already_exists(
    tutor_client: TestClient,
    classroom_note_material: ClassroomNoteMaterial,
) -> None:
    assert_response(
        tutor_client.post(
            "/api/protected/content-service/roles/tutor"
            f"/classrooms/{classroom_note_material.classroom_id}/note/storage-item/"
        ),
        expected_code=status.HTTP_409_CONFLICT,
        expected_json={"detail": "Classroom note already exists"},
    )


async def test_classroom_note_creation_storage_limit_reached(
    mock_stack: MockStack,
    tutor_user_id: int,
    tutor_client: TestClient,
    classroom_id: int,
) -> None:
    storage_limit_mock = mock_stack.enter_async_mock(
        storage_svc,
        "ensure_owner_is_under_storage_limit",
        mock=AsyncMock(
            side_effect=storage_svc.StorageLimitResponses.STORAGE_LIMIT_REACHED
        ),
    )  # limiting is tested in test_storage_svc.py

    assert_response(
        tutor_client.post(
            "/api/protected/content-service/roles/tutor"
            f"/classrooms/{classroom_id}/note/storage-item/"
        ),
        expected_code=status.HTTP_409_CONFLICT,
        expected_json={"detail": "Storage limit reached"},
    )

    storage_limit_mock.assert_awaited_once_with(owner_id=tutor_user_id)


@freeze_time()
@pytest.mark.parametrize(
    ("is_storage_limit_reached", "expected_content_token_payload"),
    [
        pytest.param(
            False,
            lfc(
                lambda classroom_note_material, tutor_user_id: (
                    ContentTokenPayloadSchema(
                        material_id=classroom_note_material.id,
                        ydoc_id=classroom_note_material.main_ydoc_id,
                        user_id=tutor_user_id,
                        can_upload_files=True,
                        can_read_files=True,
                        can_add_library_files=True,
                        ydoc_access_level=YDocAccessLevel.READ_WRITE,
                    )
                ),
            ),
            id="limit_not_reached",
        ),
        pytest.param(
            True,
            lfc(
                lambda classroom_note_material, tutor_user_id: (
                    ContentTokenPayloadSchema(
                        material_id=classroom_note_material.id,
                        ydoc_id=classroom_note_material.main_ydoc_id,
                        user_id=tutor_user_id,
                        can_upload_files=False,
                        can_read_files=True,
                        can_add_library_files=False,
                        ydoc_access_level=YDocAccessLevel.READ_ONLY,
                    )
                ),
            ),
            id="limit_reached",
        ),
    ],
)
async def test_classroom_note_storage_item_retrieving(
    mock_stack: MockStack,
    tutor_user_id: int,
    tutor_client: TestClient,
    classroom_note_material: ClassroomNoteMaterial,
    is_storage_limit_reached: bool,
    expected_content_token_payload: ContentTokenPayloadSchema,
) -> None:
    storage_limit_mock = mock_stack.enter_async_mock(
        storage_svc,
        "can_owner_edit_ydocs",
        return_value=not is_storage_limit_reached,
    )  # limiting is tested in test_storage_svc.py

    expected_content_token: str = content_token_provider.serialize_and_sign(
        expected_content_token_payload
    )

    assert_response(
        tutor_client.get(
            "/api/protected/content-service/roles/tutor"
            f"/classrooms/{classroom_note_material.classroom_id}/note/storage-item/"
        ),
        expected_json={
            "ydoc_id": classroom_note_material.main_ydoc_id,
            "content_token": expected_content_token,
        },
    )

    storage_limit_mock.assert_awaited_once_with(owner_id=tutor_user_id)


async def test_classroom_note_storage_item_retrieving_classroom_note_not_found(
    tutor_client: TestClient,
    classroom_id: int,
) -> None:
    assert_response(
        tutor_client.get(
            "/api/protected/content-service/roles/tutor"
            f"/classrooms/{classroom_id}/note/storage-item/"
        ),
        expected_code=status.HTTP_404_NOT_FOUND,
        expected_json={"detail": "Classroom note not found"},
    )
