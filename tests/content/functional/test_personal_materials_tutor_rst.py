from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from freezegun import freeze_time
from pydantic_marshals.contains import UnorderedLiteralCollection, assert_contains
from pytest_lazy_fixtures import lfc
from starlette import status
from starlette.testclient import TestClient

from app.common.config import content_token_provider
from app.common.schemas.content_sch import ContentTokenPayloadSchema, YDocAccessLevel
from app.common.utils.datetime import datetime_utc_now
from app.content.models.materials_db import PersonalMaterial
from app.content.models.ydocs_db import YDoc
from app.content.services import storage_svc
from tests.common.active_session import ActiveSession
from tests.common.assert_contains_ext import assert_nodata_response, assert_response
from tests.common.mock_stack import MockStack
from tests.common.polyfactory_ext import BaseModelFactory
from tests.common.types import AnyJSON
from tests.content import factories

pytestmark = pytest.mark.anyio


@freeze_time()
async def test_personal_material_creation(
    active_session: ActiveSession,
    mock_stack: MockStack,
    tutor_user_id: int,
    tutor_client: TestClient,
) -> None:
    storage_limit_mock = mock_stack.enter_async_mock(
        storage_svc, "ensure_owner_is_under_storage_limit", return_value=None
    )  # limiting is tested in test_storage_svc.py

    input_data = factories.PersonalMaterialInputFactory.build_json()

    material_id: UUID = assert_response(
        tutor_client.post(
            "/api/protected/content-service/roles/tutor/personal-materials/",
            json=input_data,
        ),
        expected_code=status.HTTP_201_CREATED,
        expected_json={
            **input_data,
            "id": UUID,
            "access_kind": "personal",
            "updated_at": datetime_utc_now(),
            "tag_ids": [],
        },
    ).json()["id"]

    async with active_session():
        personal_material = await PersonalMaterial.find_first_by_id(material_id)
        assert personal_material is not None
        assert_contains(personal_material, {"tutor_id": tutor_user_id})

        assert_contains(
            personal_material.main_ydoc,
            {
                "owner_id": tutor_user_id,
                "content_kind": input_data["content_kind"],
                "size_bytes": 0,
                "created_at": datetime_utc_now(),
                "updated_at": datetime_utc_now(),
            },
        )
        assert not personal_material.main_ydoc.path.exists()

        await personal_material.delete()
        await personal_material.main_ydoc.delete()

    storage_limit_mock.assert_awaited_once_with(owner_id=tutor_user_id)


async def test_personal_material_creation_storage_limit_reached(
    mock_stack: MockStack,
    tutor_user_id: int,
    tutor_client: TestClient,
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
            "/api/protected/content-service/roles/tutor/personal-materials/",
            json=factories.PersonalMaterialInputFactory.build_json(),
        ),
        expected_code=status.HTTP_409_CONFLICT,
        expected_json={"detail": "Storage limit reached"},
    )

    storage_limit_mock.assert_awaited_once_with(owner_id=tutor_user_id)


async def test_personal_material_retrieving(
    tutor_client: TestClient,
    personal_material: PersonalMaterial,
    personal_material_data: AnyJSON,
    personal_material_tag_ids: list[int],
) -> None:
    assert_response(
        tutor_client.get(
            "/api/protected/content-service/roles/tutor"
            f"/personal-materials/{personal_material.id}/"
        ),
        expected_json={
            **personal_material_data,
            "tag_ids": UnorderedLiteralCollection(personal_material_tag_ids),
        },
    )


@freeze_time()
@pytest.mark.parametrize(
    ("is_storage_limit_reached", "expected_content_token_payload"),
    [
        pytest.param(
            False,
            lfc(
                lambda personal_material, tutor_user_id: ContentTokenPayloadSchema(
                    material_id=personal_material.id,
                    ydoc_id=personal_material.main_ydoc_id,
                    user_id=tutor_user_id,
                    can_upload_files=True,
                    can_read_files=True,
                    can_add_library_files=True,
                    ydoc_access_level=YDocAccessLevel.READ_WRITE,
                ),
            ),
            id="limit_not_reached",
        ),
        pytest.param(
            True,
            lfc(
                lambda personal_material, tutor_user_id: ContentTokenPayloadSchema(
                    material_id=personal_material.id,
                    ydoc_id=personal_material.main_ydoc_id,
                    user_id=tutor_user_id,
                    can_upload_files=False,
                    can_read_files=True,
                    can_add_library_files=False,
                    ydoc_access_level=YDocAccessLevel.READ_ONLY,
                ),
            ),
            id="limit_reached",
        ),
    ],
)
async def test_personal_material_storage_item_retrieving(
    mock_stack: MockStack,
    tutor_user_id: int,
    tutor_client: TestClient,
    personal_material: PersonalMaterial,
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
            f"/personal-materials/{personal_material.id}/storage-item/"
        ),
        expected_json={
            "ydoc_id": personal_material.main_ydoc_id,
            "content_token": expected_content_token,
        },
    )

    storage_limit_mock.assert_awaited_once_with(owner_id=tutor_user_id)


async def test_personal_material_updating(
    tutor_client: TestClient,
    personal_material: PersonalMaterial,
    personal_material_data: AnyJSON,
    personal_material_tag_ids: list[int],
) -> None:
    patch_data = factories.PersonalMaterialPatchFactory.build_json()

    assert_response(
        tutor_client.patch(
            "/api/protected/content-service/roles/tutor"
            f"/personal-materials/{personal_material.id}/",
            json=patch_data,
        ),
        expected_json={
            **personal_material_data,
            **patch_data,
            "tag_ids": UnorderedLiteralCollection(personal_material_tag_ids),
        },
    )


async def test_personal_material_deleting(
    active_session: ActiveSession,
    tutor_client: TestClient,
    personal_material: PersonalMaterial,
) -> None:
    assert_nodata_response(
        tutor_client.delete(
            "/api/protected/content-service/roles/tutor"
            f"/personal-materials/{personal_material.id}/"
        )
    )

    assert not personal_material.main_ydoc.path.exists()

    async with active_session():
        assert await PersonalMaterial.find_first_by_id(personal_material.id) is None
        assert await YDoc.find_first_by_id(personal_material.main_ydoc_id) is None


personal_material_request_parametrization = pytest.mark.parametrize(
    ("method", "postfix", "body_factory"),
    [
        pytest.param("GET", "/", None, id="retrieve"),
        pytest.param("GET", "/storage-item/", None, id="retrieve-storage-item"),
        pytest.param("PATCH", "/", factories.PersonalMaterialPatchFactory, id="update"),
        pytest.param("DELETE", "/", None, id="delete"),
    ],
)


@personal_material_request_parametrization
async def test_personal_material_access_denied(
    outsider_client: TestClient,
    personal_material: PersonalMaterial,
    method: str,
    postfix: str,
    body_factory: type[BaseModelFactory[Any]] | None,
) -> None:
    assert_response(
        outsider_client.request(
            method=method,
            url=(
                "/api/protected/content-service/roles/tutor"
                f"/personal-materials/{personal_material.id}{postfix}"
            ),
            json=body_factory and body_factory.build_json(),
        ),
        expected_code=status.HTTP_403_FORBIDDEN,
        expected_json={"detail": "Material access denied"},
    )


@personal_material_request_parametrization
async def test_personal_material_not_finding(
    tutor_client: TestClient,
    deleted_personal_material_id: UUID,
    method: str,
    postfix: str,
    body_factory: type[BaseModelFactory[Any]] | None,
) -> None:
    assert_response(
        tutor_client.request(
            method=method,
            url=(
                "/api/protected/content-service/roles/tutor"
                f"/personal-materials/{deleted_personal_material_id}{postfix}"
            ),
            json=body_factory and body_factory.build_json(),
        ),
        expected_code=status.HTTP_404_NOT_FOUND,
        expected_json={"detail": "Material not found"},
    )
