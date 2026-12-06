from starlette import status

from app.common.fastapi_ext import APIRouterExt
from app.users.dependencies.users_dep import UserByID
from app.users.models.users_db import User
from app.users.utils.users import UserEmailResponses, is_email_unique

router = APIRouterExt(tags=["users mub"])


@router.post(
    "/v2/users/",
    status_code=status.HTTP_201_CREATED,
    response_model=User.FullSchema,
    responses=UserEmailResponses.responses(),
    summary="Create a new user",
)
async def create_user_v2(user_data: User.InputV2Schema) -> User:
    if not await is_email_unique(user_data.email):
        raise UserEmailResponses.EMAIL_IN_USE
    return await User.create(**user_data.model_dump())


@router.get(
    "/users/{user_id}/",
    response_model=User.FullSchema,
    summary="Retrieve any user by id",
)
async def retrieve_user(user: UserByID) -> User:
    return user


@router.patch(
    "/users/{user_id}/",
    response_model=User.FullSchema,
    responses=UserEmailResponses.responses(),
    summary="Update any user's data by id",
)
async def update_user(user: UserByID, user_data: User.PatchMUBSchema) -> User:
    if not await is_email_unique(user_data.email, user.email):
        raise UserEmailResponses.EMAIL_IN_USE
    user.update(**user_data.model_dump(exclude_defaults=True))
    return user


@router.delete(
    "/users/{user_id}/",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete any user by id",
)
async def delete_user(user: UserByID) -> None:
    await user.delete()
    user.avatar_path.unlink(missing_ok=True)
