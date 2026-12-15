from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum, auto
from typing import Annotated, ClassVar, Literal, Self

from pydantic import AwareDatetime, BaseModel, Field
from pydantic_marshals.sqlalchemy import MappedModel
from sqlalchemy import DateTime, Enum, Select, String, Text, select, update
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.functions import count

from app.classrooms.config import Base
from app.common.sqlalchemy_ext import db
from app.common.utils.datetime import datetime_utc_now


class ClassroomKind(StrEnum):
    INDIVIDUAL = auto()
    GROUP = auto()


class ClassroomStatus(StrEnum):
    ACTIVE = auto()
    PAUSED = auto()
    LOCKED = auto()  # system-only
    FINISHED = auto()


UserClassroomStatus = Literal[
    ClassroomStatus.ACTIVE,
    ClassroomStatus.PAUSED,
    ClassroomStatus.FINISHED,
]


class ClassroomCursorSchema(BaseModel):
    created_at: AwareDatetime


class ClassroomFiltersSchema(BaseModel):
    statuses: Annotated[
        set[ClassroomStatus] | None,
        Field(min_length=1, max_length=len(ClassroomStatus)),
    ] = None


class ClassroomSearchRequestSchema(BaseModel):
    cursor: ClassroomCursorSchema | None = None
    limit: Annotated[int, Field(gt=0, lt=100)] = 12
    filters: ClassroomFiltersSchema


class Classroom(Base):
    __tablename__: str | None = "classrooms"

    id: Mapped[int] = mapped_column(primary_key=True)
    tutor_id: Mapped[int] = mapped_column(index=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime_utc_now
    )

    kind: Mapped[ClassroomKind] = mapped_column(Enum(ClassroomKind))
    status: Mapped[ClassroomStatus] = mapped_column(
        Enum(ClassroomStatus), default=ClassroomStatus.ACTIVE
    )

    subject_id: Mapped[int | None] = mapped_column(default=None)
    description: Mapped[str | None] = mapped_column(Text, default=None)

    __mapper_args__ = {
        "polymorphic_on": kind,
        "polymorphic_abstract": True,
    }

    NameType = Annotated[str, Field(min_length=1, max_length=100)]
    DescriptionType = Annotated[str | None, Field(min_length=1)]

    BaseInputSchema = MappedModel.create(
        columns=[subject_id, (description, DescriptionType)]
    )
    BasePatchSchema = BaseInputSchema.as_patch()
    TutorIDSchema = MappedModel.create(columns=[tutor_id])
    ClassroomIDSchema = MappedModel.create(columns=[id])
    BaseResponseSchema = BaseInputSchema.extend(
        columns=[
            id,
            status,
            (created_at, AwareDatetime),
        ],
    )

    @classmethod
    def select_by_search_params(
        cls,
        search_params: ClassroomSearchRequestSchema,
    ) -> Select[tuple[Self]]:
        stmt = select(cls)

        if search_params.filters.statuses is not None:
            stmt = stmt.filter(cls.status.in_(search_params.filters.statuses))

        if search_params.cursor is not None:
            stmt = stmt.filter(cls.created_at < search_params.cursor.created_at)

        return stmt.order_by(cls.created_at.desc()).limit(search_params.limit)

    @classmethod
    async def find_paginated_by_tutor_id(
        cls,
        tutor_id: int,
        search_params: ClassroomSearchRequestSchema,
    ) -> Sequence[Self]:
        return await db.get_all(
            cls.select_by_search_params(search_params).filter_by(tutor_id=tutor_id)
        )

    @classmethod
    async def get_status_counts_by_tutor_id(
        cls,
        tutor_id: int,
    ) -> dict[ClassroomStatus, int]:
        stmt = (
            select(cls.status, count())
            .filter_by(tutor_id=tutor_id)
            .group_by(cls.status)
        )
        return dict((await db.session.execute(stmt)).tuples().all())

    @classmethod
    async def count_active_classrooms_by_tutor_id(cls, tutor_id: int) -> int:
        return await cls.count_by_kwargs(
            cls.id,
            tutor_id=tutor_id,
            status=ClassroomStatus.ACTIVE,
        )

    @classmethod
    async def lock_all_active_classrooms_by_tutor_id(cls, tutor_id: int) -> None:
        stmt = (
            update(cls)
            .filter_by(tutor_id=tutor_id, status=ClassroomStatus.ACTIVE)
            .values(status=ClassroomStatus.LOCKED)
        )
        await db.session.execute(stmt)

    @classmethod
    async def unlock_classrooms_by_tutor_id(cls, tutor_id: int, limit: int) -> None:
        classroom_ids_to_unlock = (
            select(cls.id)
            .filter_by(tutor_id=tutor_id, status=ClassroomStatus.LOCKED)
            .order_by(cls.created_at.desc())
            .limit(limit)
        )
        stmt = (
            update(cls)
            .filter(cls.id.in_(classroom_ids_to_unlock))
            .values(status=ClassroomStatus.ACTIVE)
        )
        await db.session.execute(stmt)


class IndividualClassroom(Classroom):
    __tablename__ = None
    __mapper_args__ = {
        "polymorphic_identity": ClassroomKind.INDIVIDUAL,
        "polymorphic_load": "inline",
    }

    tutor_name: Mapped[str] = mapped_column(String(100), nullable=True)

    student_id: Mapped[int] = mapped_column(nullable=True)
    student_name: Mapped[str] = mapped_column(String(100), nullable=True)
    student_name_override: Mapped[str | None] = mapped_column(String(100), default=None)

    OverrideSchema = MappedModel.create(
        columns=[(student_name_override, Classroom.NameType | None, "name_override")],
    )
    InputSchema = MappedModel.create(bases=[Classroom.BaseInputSchema])
    PatchSchema = OverrideSchema.as_patch().extend(bases=[Classroom.BasePatchSchema])
    BaseResponseSchema = MappedModel.create(
        bases=[Classroom.BaseResponseSchema],
        extra_fields={
            "kind": (Literal[ClassroomKind.INDIVIDUAL], ClassroomKind.INDIVIDUAL)
        },
    )
    TutorResponseSchema = BaseResponseSchema.extend(
        columns=[
            (student_id, int),
            (student_name, Classroom.NameType, "name"),
            (student_name_override, Classroom.NameType | None, "name_override"),
        ],
    )
    StudentResponseSchema = BaseResponseSchema.extend(
        bases=[Classroom.TutorIDSchema],
        columns=[(tutor_name, Classroom.NameType, "name")],
    )

    @classmethod
    async def find_classroom_id_by_users(
        cls, tutor_id: int, student_id: int
    ) -> int | None:
        return await db.get_first(
            select(cls.id).filter_by(
                tutor_id=tutor_id,
                student_id=student_id,
            )
        )


class GroupClassroom(Classroom):
    __tablename__ = None
    __mapper_args__ = {
        "polymorphic_identity": ClassroomKind.GROUP,
        "polymorphic_load": "inline",
    }

    max_enrollments_count_per_group: ClassVar[int] = 15

    group_name: Mapped[str] = mapped_column(String(100), nullable=True)
    enrollments_count: Mapped[int] = mapped_column(nullable=True)
    # TODO avatar?

    NameSchema = MappedModel.create(
        columns=[(group_name, Classroom.NameType, "name")],
    )
    InputSchema = NameSchema.extend(bases=[Classroom.BaseInputSchema])
    PatchSchema = InputSchema.as_patch().extend(bases=[Classroom.BasePatchSchema])
    BaseResponseSchema = NameSchema.extend(
        columns=[enrollments_count],
        bases=[Classroom.BaseResponseSchema],
        extra_fields={"kind": (Literal[ClassroomKind.GROUP], ClassroomKind.GROUP)},
    )
    TutorResponseSchema = BaseResponseSchema.extend()
    StudentPreviewSchema = NameSchema.extend(
        columns=[enrollments_count],
        bases=[Classroom.ClassroomIDSchema],
    )
    StudentResponseSchema = BaseResponseSchema.extend(
        bases=[Classroom.TutorIDSchema],
    )

    @property
    def is_full(self) -> bool:
        return self.enrollments_count >= self.max_enrollments_count_per_group

    @classmethod
    async def update_enrollments_count_by_group_classroom_id(
        cls, group_classroom_id: int, delta: int
    ) -> None:
        stmt = (
            update(cls)
            .filter_by(id=group_classroom_id)
            .values(enrollments_count=cls.enrollments_count + delta)
        )
        await db.session.execute(stmt)


AnyClassroom = IndividualClassroom | GroupClassroom

TutorClassroomResponseSchema = Annotated[  # schema for the tutor to see
    IndividualClassroom.TutorResponseSchema | GroupClassroom.TutorResponseSchema,
    Field(discriminator="kind"),
]
StudentClassroomResponseSchema = Annotated[  # schema for the student to see
    IndividualClassroom.StudentResponseSchema | GroupClassroom.StudentResponseSchema,
    Field(discriminator="kind"),
]
