from unittest.mock import MagicMock, call

import pytest
from faker import Faker
from pydantic_marshals.contains import assert_contains

from app.common.metrics import PythonHeapMetricsCollector
from tests.common.mock_stack import MockStack


def generate_tracked_objects(object_counts: list[tuple[str, int]]) -> list[object]:
    return [
        type(type_name, (), {})()
        for type_name, count in object_counts
        for _ in range(count)
    ]


def generate_type_name(faker: Faker, index: int) -> str:
    return f"{faker.word()}_{index}"


@pytest.fixture()
def heap_metrics_collector() -> PythonHeapMetricsCollector:
    return PythonHeapMetricsCollector()


@pytest.mark.parametrize(
    ("snapshot_exists", "is_fresh"),
    [
        pytest.param(False, False, id="missing"),
        pytest.param(True, True, id="fresh"),
        pytest.param(True, False, id="expired"),
    ],
)
def test_heap_snapshot_expiry_detection(
    faker: Faker,
    mock_stack: MockStack,
    heap_metrics_collector: PythonHeapMetricsCollector,
    snapshot_exists: bool,
    is_fresh: bool,
) -> None:
    snapshot_timestamp: int = faker.pyint()
    snapshot_age: int = (
        faker.pyint(
            min_value=0,
            max_value=PythonHeapMetricsCollector.heap_snapshot_ttl_seconds - 1,
        )
        if is_fresh
        else PythonHeapMetricsCollector.heap_snapshot_ttl_seconds
    )
    if snapshot_exists:
        heap_metrics_collector._heap_snapshot_at = snapshot_timestamp
    time_mock = mock_stack.enter_mock("app.common.metrics.time")
    time_mock.monotonic.return_value = snapshot_timestamp + snapshot_age

    assert heap_metrics_collector._is_heap_snapshot_expired() == (not is_fresh)

    if snapshot_exists:
        time_mock.monotonic.assert_called_once_with()
    else:
        time_mock.monotonic.assert_not_called()


@pytest.mark.parametrize(
    "has_overflow",
    [
        pytest.param(False, id="without_overflow"),
        pytest.param(True, id="with_overflow"),
    ],
)
def test_counting_objects_by_type(
    faker: Faker,
    heap_metrics_collector: PythonHeapMetricsCollector,
    has_overflow: bool,
) -> None:
    type_count: int = (
        PythonHeapMetricsCollector.most_common_type_count + 1
        if has_overflow
        else faker.pyint(
            min_value=1,
            max_value=PythonHeapMetricsCollector.most_common_type_count,
        )
    )
    object_counts: list[tuple[str, int]] = [
        (generate_type_name(faker, index), faker.pyint(min_value=1))
        for index in range(type_count)
    ]
    other_type_count: int = max(count for _, count in object_counts) + 1
    if has_overflow:
        object_counts.append(
            (PythonHeapMetricsCollector.other_type_label, other_type_count)
        )
    sorted_object_counts: list[tuple[str, int]] = sorted(
        object_counts[:-1] if has_overflow else object_counts,
        key=lambda item: item[1],
        reverse=True,
    )
    selected_counts: list[tuple[str, int]] = sorted_object_counts[
        : PythonHeapMetricsCollector.most_common_type_count
    ]
    other_count: int = (
        sorted_object_counts[-1][1] + other_type_count if has_overflow else 0
    )

    assert_contains(
        heap_metrics_collector._count_objects_by_type(
            generate_tracked_objects(object_counts)
        ),
        {
            **dict(selected_counts),
            **(
                {PythonHeapMetricsCollector.other_type_label: other_count}
                if other_count > 0
                else {}
            ),
        },
    )


@pytest.mark.parametrize(
    "is_expired",
    [
        pytest.param(False, id="fresh"),
        pytest.param(True, id="expired"),
    ],
)
def test_refreshing_heap_snapshot_if_expired(
    faker: Faker,
    mock_stack: MockStack,
    heap_metrics_collector: PythonHeapMetricsCollector,
    is_expired: bool,
) -> None:
    previous_object_counts: list[tuple[str, int]] = [
        (generate_type_name(faker, 0), faker.pyint(min_value=1)),
    ]
    previous_tracked_objects_count: int = sum(
        count for _, count in previous_object_counts
    )
    previous_timestamp: int = faker.pyint()
    refreshed_object_counts: list[tuple[str, int]] = [
        (
            generate_type_name(faker, 1),
            previous_tracked_objects_count + faker.pyint(min_value=1),
        ),
    ]
    tracked_objects: list[object] = generate_tracked_objects(refreshed_object_counts)
    refreshed_timestamp: int = previous_timestamp + faker.pyint(min_value=1)
    heap_metrics_collector._heap_objects_by_type = dict(previous_object_counts)
    heap_metrics_collector._tracked_objects_count = previous_tracked_objects_count
    heap_metrics_collector._heap_snapshot_at = previous_timestamp

    is_expired_mock = mock_stack.enter_mock(
        heap_metrics_collector,
        "_is_heap_snapshot_expired",
        return_value=is_expired,
    )
    get_objects_mock = mock_stack.enter_mock(
        "app.common.metrics.gc.get_objects",
        return_value=tracked_objects,
    )
    count_objects_mock = mock_stack.enter_mock(
        heap_metrics_collector,
        "_count_objects_by_type",
        return_value=dict(refreshed_object_counts),
    )
    time_mock = mock_stack.enter_mock("app.common.metrics.time")
    time_mock.monotonic.return_value = refreshed_timestamp

    heap_metrics_collector._refresh_heap_snapshot_if_expired()

    assert_contains(
        {
            "objects_by_type": heap_metrics_collector._heap_objects_by_type,
            "tracked_objects_count": heap_metrics_collector._tracked_objects_count,
            "snapshot_at": heap_metrics_collector._heap_snapshot_at,
        },
        {
            "objects_by_type": dict(
                refreshed_object_counts if is_expired else previous_object_counts
            ),
            "tracked_objects_count": (
                len(tracked_objects) if is_expired else previous_tracked_objects_count
            ),
            "snapshot_at": refreshed_timestamp if is_expired else previous_timestamp,
        },
    )

    is_expired_mock.assert_called_once_with()
    if is_expired:
        get_objects_mock.assert_called_once_with()
        count_objects_mock.assert_called_once_with(tracked_objects)
        time_mock.monotonic.assert_called_once_with()
    else:
        get_objects_mock.assert_not_called()
        count_objects_mock.assert_not_called()
        time_mock.monotonic.assert_not_called()


def test_collecting(
    faker: Faker,
    mock_stack: MockStack,
    heap_metrics_collector: PythonHeapMetricsCollector,
) -> None:
    object_counts: list[tuple[str, int]] = [
        (generate_type_name(faker, 0), faker.pyint(min_value=1)),
        (generate_type_name(faker, 1), faker.pyint(min_value=1)),
    ]
    allocated_blocks_count: int = faker.pyint(min_value=0)
    orchestration_mock = MagicMock()
    heap_metrics_collector._heap_objects_by_type = dict(object_counts)
    heap_metrics_collector._tracked_objects_count = sum(
        count for _, count in object_counts
    )
    heap_metrics_collector._lock = orchestration_mock.lock
    mock_stack.enter_mock(
        heap_metrics_collector,
        "_refresh_heap_snapshot_if_expired",
        mock=orchestration_mock.refresh,
    )
    getallocatedblocks_mock = mock_stack.enter_mock(
        "app.common.metrics.sys.getallocatedblocks",
        return_value=allocated_blocks_count,
    )

    assert_contains(
        heap_metrics_collector.collect(),
        [
            {
                "name": "python_heap_objects",
                "type": "gauge",
                "samples": [
                    {"labels": {"type": type_name}, "value": count}
                    for type_name, count in object_counts
                ],
            },
            {
                "name": "python_heap_objects_tracked",
                "type": "gauge",
                "samples": [
                    {
                        "labels": {},
                        "value": sum(count for _, count in object_counts),
                    }
                ],
            },
            {
                "name": "python_allocated_blocks",
                "type": "gauge",
                "samples": [{"labels": {}, "value": allocated_blocks_count}],
            },
        ],
    )

    assert orchestration_mock.mock_calls == [
        call.lock.__enter__(),
        call.refresh(),
        call.lock.__exit__(None, None, None),
    ]
    getallocatedblocks_mock.assert_called_once_with()
