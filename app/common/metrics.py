import gc
import sys
import time
from collections import Counter
from threading import Lock
from typing import ClassVar

from prometheus_client.core import GaugeMetricFamily, Metric
from prometheus_client.registry import Collector


class PythonHeapMetricsCollector(Collector):
    heap_snapshot_ttl_seconds: ClassVar[int] = 10 * 60
    most_common_type_count: ClassVar[int] = 30
    other_type_label: ClassVar[str] = "other"

    def __init__(self) -> None:
        self._lock = Lock()
        self._heap_objects_by_type: dict[str, int] = {}
        self._tracked_objects_count: int = 0
        self._heap_snapshot_at: float | None = None

    def _is_heap_snapshot_expired(self) -> bool:
        return (
            self._heap_snapshot_at is None
            or time.monotonic() - self._heap_snapshot_at
            >= self.heap_snapshot_ttl_seconds
        )

    def _count_objects_by_type(self, tracked_objects: list[object]) -> dict[str, int]:
        object_counts_by_type = Counter(
            type(tracked_object).__name__ for tracked_object in tracked_objects
        )
        common_types = [
            (type_name, count)
            for type_name, count in object_counts_by_type.most_common()
            if type_name != self.other_type_label
        ][: self.most_common_type_count]
        common_type_names = {type_name for type_name, _ in common_types}
        other_count = sum(
            count
            for type_name, count in object_counts_by_type.items()
            if type_name not in common_type_names
        )
        if other_count == 0:
            return dict(common_types)
        return {**dict(common_types), self.other_type_label: other_count}

    def _refresh_heap_snapshot_if_expired(self) -> None:
        if not self._is_heap_snapshot_expired():
            return

        tracked_objects = gc.get_objects()
        self._heap_objects_by_type = self._count_objects_by_type(tracked_objects)
        self._tracked_objects_count = len(tracked_objects)
        self._heap_snapshot_at = time.monotonic()

    def _build_heap_objects_metric(self) -> GaugeMetricFamily:
        heap_objects = GaugeMetricFamily(
            "python_heap_objects",
            "Number of objects tracked by the garbage collector, by type.",
            labels=["type"],
        )
        for type_name, object_count in self._heap_objects_by_type.items():
            heap_objects.add_metric([type_name], object_count)
        return heap_objects

    def _build_tracked_objects_metric(self) -> GaugeMetricFamily:
        return GaugeMetricFamily(
            "python_heap_objects_tracked",
            "Number of objects tracked by the Python garbage collector.",
            value=self._tracked_objects_count,
        )

    def _build_allocated_blocks_metric(self) -> GaugeMetricFamily:
        return GaugeMetricFamily(
            "python_allocated_blocks",
            "Number of memory blocks currently allocated by the Python interpreter.",
            value=sys.getallocatedblocks(),
        )

    def collect(self) -> list[Metric]:
        with self._lock:
            self._refresh_heap_snapshot_if_expired()
            return [
                self._build_heap_objects_metric(),
                self._build_tracked_objects_metric(),
                self._build_allocated_blocks_metric(),
            ]
