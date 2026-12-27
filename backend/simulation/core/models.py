from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from .warehouse import Cell, is_cell


class RobotState(StrEnum):
    IDLE = "idle"
    TO_PICKUP = "to_pickup"
    LOADING = "loading"
    TO_DROPOFF = "to_dropoff"
    UNLOADING = "unloading"


class TaskStatus(StrEnum):
    PENDING = "pending"
    WAITING = "waiting"
    ASSIGNED = "assigned"
    PICKED_UP = "picked_up"
    COMPLETED = "completed"


@dataclass(frozen=True, slots=True)
class Robot:
    id: str
    position: Cell
    state: RobotState = RobotState.IDLE
    task_id: str | None = None
    service_remaining: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id:
            raise ValueError("Robot ID must be a non-empty string")
        if not is_cell(self.position):
            raise ValueError("Robot position must be a pair of integers")


@dataclass(frozen=True, slots=True)
class TransportTask:
    id: str
    pickup_id: str
    dropoff_id: str
    arrival_tick: int = 0

    def __post_init__(self) -> None:
        if not all(isinstance(value, str) and value for value in (
            self.id, self.pickup_id, self.dropoff_id,
        )):
            raise ValueError("Task and station IDs must be non-empty strings")
        if type(self.arrival_tick) is not int or self.arrival_tick < 0:
            raise ValueError("Task arrival tick must be a non-negative integer")


@dataclass(frozen=True, slots=True)
class TaskState:
    task: TransportTask
    status: TaskStatus
    robot_id: str | None = None
    completed_tick: int | None = None
    assigned_tick: int | None = None
    picked_up_tick: int | None = None


@dataclass(frozen=True, slots=True)
class Snapshot:
    tick: int
    robots: Mapping[str, Robot]
    tasks: Mapping[str, TaskState]
