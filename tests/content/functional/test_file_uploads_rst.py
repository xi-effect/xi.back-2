import random
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from faker import Faker
from freezegun import freeze_time
from PIL import Image
from pydantic_marshals.contains import assert_contains
from pytest_lazy_fixtures import lf, lfc
from starlette import status
from starlette.testclient import TestClient

from app.common.config import content_token_provider
from app.common.schemas.content_sch import FileKind
from app.common.utils.datetime import datetime_utc_now
from app.content.models.files_db import File
from app.content.models.ydoc_files_db import YDocFile
from app.content.models.ydocs_db import YDoc
from app.content.services import storage_svc
from tests.common.active_session import ActiveSession
from tests.common.assert_contains_ext import assert_response
from tests.common.mock_stack import MockStack
from tests.content import factories
from tests.content.conftest import (
    CONTENT_TYPES_AND_FILE_EXTENSIONS,
    ContentTokenGeneratorProtocol,
    FileInputData,
)

pytestmark = pytest.mark.anyio


@freeze_time()
async def test_file_uploading(
    active_session: ActiveSession,
    mock_stack: MockStack,
    authorized_user_id: int,
    authorized_client: TestClient,
    material_id: UUID,
    ydoc: YDoc,
    parametrized_file_input_data: FileInputData,
) -> None:
    content_token = content_token_provider.serialize_and_sign(
        factories.ContentTokenPayloadFactory.build(
            material_id=material_id,
            ydoc_id=ydoc.id,
            user_id=authorized_user_id,
            can_upload_files=True,
        )
    )

    storage_limit_mock = mock_stack.enter_async_mock(
        storage_svc, "ensure_owner_can_upload_file"
    )  # limiting is tested in test_storage_svc.py

    file_id: UUID = assert_response(
        authorized_client.post(
            "/api/protected/content-service/files/",
            headers={"X-Content-Token": content_token},
            files={
                "upload": (
                    parametrized_file_input_data.name,
                    parametrized_file_input_data.input_content,
                    parametrized_file_input_data.content_type,
                )
            },
        ),
        expected_code=status.HTTP_201_CREATED,
        expected_json={
            "id": UUID,
            "name": parametrized_file_input_data.stem,
            "extension": parametrized_file_input_data.stored_extension,
            "kind": parametrized_file_input_data.kind,
            "content_type": parametrized_file_input_data.stored_content_type,
            "size_bytes": len(parametrized_file_input_data.processed_content),
            "created_at": datetime_utc_now(),
            "tag_ids": [],
        },
    ).json()["id"]

    async with active_session():
        ydoc_file = await YDocFile.find_first_by_ids(
            ydoc_id=ydoc.id,
            file_id=file_id,
        )
        assert ydoc_file is not None

        file = await File.find_first_by_id(file_id)
        assert file is not None

        assert_contains(
            {
                "owner_id": file.owner_id,
                "uploader_id": file.uploader_id,
            },
            {
                "owner_id": ydoc.owner_id,
                "uploader_id": authorized_user_id,
            },
        )

        assert file.path.is_file()
        with file.path.open("rb") as f:
            real_file_content = f.read()

        if parametrized_file_input_data.content_type.startswith("image/"):
            image_result = Image.open(BytesIO(real_file_content))
            try:
                image_result.verify()
            except Exception as e:
                raise AssertionError("Invalid resulting image") from e

            assert_contains(
                {
                    "image_format": image_result.format,
                    "image_content": real_file_content,
                },
                {
                    "image_format": "WEBP",
                    "image_content": parametrized_file_input_data.processed_content,
                },
            )
        else:
            assert real_file_content == parametrized_file_input_data.processed_content

        await file.delete()

    storage_limit_mock.assert_awaited_once_with(
        owner_id=ydoc.owner_id,
        file_kind=parametrized_file_input_data.kind,
        upload_size=len(parametrized_file_input_data.input_content),
    )


@freeze_time()
async def test_file_uploading_with_unrecognized_content(
    faker: Faker,
    active_session: ActiveSession,
    mock_stack: MockStack,
    authorized_user_id: int,
    authorized_client: TestClient,
    material_id: UUID,
    ydoc: YDoc,
    uncategorized_file_content: bytes,
) -> None:
    content_token = content_token_provider.serialize_and_sign(
        factories.ContentTokenPayloadFactory.build(
            material_id=material_id,
            ydoc_id=ydoc.id,
            user_id=authorized_user_id,
            can_upload_files=True,
        )
    )

    storage_limit_mock = mock_stack.enter_async_mock(
        storage_svc, "ensure_owner_can_upload_file"
    )  # limiting is tested in test_storage_svc.py

    content_type, file_extension = random.choice(CONTENT_TYPES_AND_FILE_EXTENSIONS)
    upload_filename = faker.file_name(extension=file_extension)

    file_id: UUID = assert_response(
        authorized_client.post(
            "/api/protected/content-service/files/",
            headers={"X-Content-Token": content_token},
            files={
                "upload": (
                    upload_filename,
                    uncategorized_file_content,
                    content_type,
                )
            },
        ),
        expected_code=status.HTTP_201_CREATED,
        expected_json={
            "id": UUID,
            "name": Path(upload_filename).stem,
            "extension": file_extension,
            "kind": FileKind.UNCATEGORIZED,
            "content_type": content_type,
            "size_bytes": len(uncategorized_file_content),
            "created_at": datetime_utc_now(),
            "tag_ids": [],
        },
    ).json()["id"]

    async with active_session():
        file = await File.find_first_by_id(file_id)
        assert file is not None
        await file.delete()

    storage_limit_mock.assert_awaited_once_with(
        owner_id=ydoc.owner_id,
        file_kind=FileKind.UNCATEGORIZED,
        upload_size=len(uncategorized_file_content),
    )


@pytest.mark.parametrize(
    "file_input_data",
    [
        pytest.param(lf("webp_image_file_input_data"), id="webp"),
        pytest.param(lf("png_image_file_input_data"), id="png"),
        pytest.param(lf("pdf_document_file_input_data"), id="pdf"),
        pytest.param(lf("wav_audio_file_input_data"), id="wav"),
        pytest.param(lf("pptx_presentation_file_input_data"), id="pptx"),
    ],
)
async def test_file_uploading_content_type_mismatch(
    faker: Faker,
    content_token_generator: ContentTokenGeneratorProtocol,
    authorized_user_id: int,
    authorized_client: TestClient,
    material_id: UUID,
    ydoc: YDoc,
    file_input_data: FileInputData,
) -> None:
    content_token = content_token_generator(
        material_id,
        ydoc.id,
        authorized_user_id,
        can_upload_files=True,
    )

    content_type, file_extension = random.choice(
        [
            (content_type, file_extension)
            for content_type, file_extension in CONTENT_TYPES_AND_FILE_EXTENSIONS
            if content_type != file_input_data.content_type
        ]
    )

    assert_response(
        authorized_client.post(
            "/api/protected/content-service/files/",
            headers={"X-Content-Token": content_token},
            files={
                "upload": (
                    faker.file_name(extension=file_extension),
                    file_input_data.input_content,
                    content_type,
                )
            },
        ),
        expected_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        expected_json={"detail": "File content doesn't match the content-type header"},
    )


async def test_file_uploading_storage_limit_reached(
    mock_stack: MockStack,
    authorized_user_id: int,
    authorized_client: TestClient,
    content_token_generator: ContentTokenGeneratorProtocol,
    material_id: UUID,
    ydoc: YDoc,
    uncategorized_file_input_data: FileInputData,
) -> None:
    content_token = content_token_generator(
        material_id,
        ydoc.id,
        authorized_user_id,
        can_upload_files=True,
    )

    storage_limit_mock = mock_stack.enter_async_mock(
        storage_svc,
        "ensure_owner_can_upload_file",
        mock=AsyncMock(
            side_effect=storage_svc.StorageLimitResponses.STORAGE_LIMIT_REACHED
        ),
    )  # limiting is tested in test_storage_svc.py

    assert_response(
        authorized_client.post(
            "/api/protected/content-service/files/",
            headers={"X-Content-Token": content_token},
            files={
                "upload": (
                    uncategorized_file_input_data.name,
                    uncategorized_file_input_data.input_content,
                    uncategorized_file_input_data.content_type,
                )
            },
        ),
        expected_code=status.HTTP_409_CONFLICT,
        expected_json={"detail": "Storage limit reached"},
    )

    storage_limit_mock.assert_awaited_once_with(
        owner_id=ydoc.owner_id,
        file_kind=uncategorized_file_input_data.kind,
        upload_size=len(uncategorized_file_input_data.input_content),
    )


async def test_file_uploading_file_too_large(
    mock_stack: MockStack,
    authorized_user_id: int,
    authorized_client: TestClient,
    content_token_generator: ContentTokenGeneratorProtocol,
    material_id: UUID,
    ydoc: YDoc,
    uncategorized_file_input_data: FileInputData,
) -> None:
    content_token = content_token_generator(
        material_id,
        ydoc.id,
        authorized_user_id,
        can_upload_files=True,
    )

    file_size_mock = mock_stack.enter_async_mock(
        storage_svc,
        "ensure_owner_can_upload_file",
        mock=AsyncMock(side_effect=storage_svc.FileSizeResponses.FILE_TOO_LARGE),
    )  # limiting is tested in test_storage_svc.py

    assert_response(
        authorized_client.post(
            "/api/protected/content-service/files/",
            headers={"X-Content-Token": content_token},
            files={
                "upload": (
                    uncategorized_file_input_data.name,
                    uncategorized_file_input_data.input_content,
                    uncategorized_file_input_data.content_type,
                )
            },
        ),
        expected_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        expected_json={"detail": "File too large"},
    )

    file_size_mock.assert_awaited_once_with(
        owner_id=ydoc.owner_id,
        file_kind=uncategorized_file_input_data.kind,
        upload_size=len(uncategorized_file_input_data.input_content),
    )


@pytest.mark.parametrize(
    "content_token",
    [
        pytest.param(
            lfc(
                "content_token_generator",
                lf("material_id"),
                lf("ydoc.id"),
                lf("outsider_user_id"),
                can_upload_files=True,
            ),
            id="incorrect_user",
        ),
        pytest.param(
            lfc("faker.password"),
            id="malformed_token",
        ),
    ],
)
async def test_file_uploading_invalid_token(
    authorized_client: TestClient,
    uncategorized_file_input_data: FileInputData,
    content_token: str,
) -> None:
    assert_response(
        authorized_client.post(
            "/api/protected/content-service/files/",
            headers={"X-Content-Token": content_token},
            files={
                "upload": (
                    uncategorized_file_input_data.name,
                    uncategorized_file_input_data.input_content,
                    uncategorized_file_input_data.content_type,
                )
            },
        ),
        expected_code=status.HTTP_403_FORBIDDEN,
        expected_json={"detail": "Invalid content token"},
    )


async def test_file_uploading_insufficient_permissions(
    content_token_generator: ContentTokenGeneratorProtocol,
    authorized_user_id: int,
    authorized_client: TestClient,
    material_id: UUID,
    ydoc: YDoc,
    uncategorized_file_input_data: FileInputData,
) -> None:
    content_token = content_token_generator(
        material_id,
        ydoc.id,
        authorized_user_id,
        can_upload_files=False,
    )

    assert_response(
        authorized_client.post(
            "/api/protected/content-service/files/",
            headers={"X-Content-Token": content_token},
            files={
                "upload": (
                    uncategorized_file_input_data.name,
                    uncategorized_file_input_data.input_content,
                    uncategorized_file_input_data.content_type,
                )
            },
        ),
        expected_code=status.HTTP_403_FORBIDDEN,
        expected_json={"detail": "Insufficient content token permissions"},
    )


async def test_file_uploading_ydoc_not_found(
    content_token_generator: ContentTokenGeneratorProtocol,
    authorized_user_id: int,
    authorized_client: TestClient,
    material_id: UUID,
    missing_ydoc_id: UUID,
    uncategorized_file_input_data: FileInputData,
) -> None:
    content_token = content_token_generator(
        material_id,
        missing_ydoc_id,
        authorized_user_id,
        can_upload_files=True,
    )

    assert_response(
        authorized_client.post(
            "/api/protected/content-service/files/",
            headers={"X-Content-Token": content_token},
            files={
                "upload": (
                    uncategorized_file_input_data.name,
                    uncategorized_file_input_data.input_content,
                    uncategorized_file_input_data.content_type,
                )
            },
        ),
        expected_code=status.HTTP_404_NOT_FOUND,
        expected_json={"detail": "YDoc not found"},
    )
